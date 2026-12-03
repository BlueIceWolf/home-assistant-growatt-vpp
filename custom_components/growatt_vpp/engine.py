"""One bounded Growatt VPP control step, called by a Home Assistant automation.

No daemon, credentials or external Python packages. Positive AC battery power
means charging here. The original diagnostic program uses DC power separately.
"""
import argparse
import json
import math
import os
import time
from pathlib import Path
from urllib.request import urlopen
import socket, struct
from datetime import datetime, timezone


# Growatt VPP V2.01, table 3-1. Recognition is separate from commissioning.
FAMILIES = {
    3502: 'SPH 3000-6000TL BL', 3735: 'SPA 3000-6000TL BL',
    3725: 'SPA 4000-10000TL3 BH-UP', 3601: 'SPH 4000-10000TL3 BH-UP',
    5100: 'MIN 2500-6000TL-XH/XH(P)', 5200: 'MIC/MIN 2500-6000TL-X/X2',
    5201: 'MIN 7000-10000TL-X/X2', 5400: 'MOD-XH/MID-XH',
    5601: 'WIT 100KTL3-H', 5800: 'WIS 215KTL3',
}
TESTED_FIRMWARE = [22849, 12590, 12288, 23108, 16705, 8]


def read_identity(client):
    dtc = client.read(30000)[0]
    words = client.read(9, 6)
    rating = u32(client.read(30026, 2)) * .1
    family = FAMILIES.get(dtc, f'Unbekannte Growatt-Familie (DTC {dtc})')
    return {'dtc': dtc, 'family': family, 'firmware': ascii_words(words[:3]),
            'rated_bdc_w': rating, 'raw': {'firmware': words},
            'model': f'{family} / BDC {rating / 1000:g} kW'}


def profile_for(snapshot):
    dtc = snapshot['dtc']
    profile = {'dtc': dtc, 'family': FAMILIES.get(dtc, 'Unbekannt'),
               'firmware_words': TESTED_FIRMWARE.copy(), 'rated_bdc_w': 10000,
               'charge_test_passed': dtc in (3725, 3601),
               'hold_test_passed': dtc == 3725, 'lease_expiry_passed': dtc in (3725, 3601),
               'sleep_test_passed': dtc in (3725, 3601), 'ready_states': (5, 6) if dtc == 3601 else (6,),
               'max_charge_w': 500 if dtc == 3601 else 10000}
    return profile


def hardware_details(snapshot):
    profile = profile_for(snapshot)
    try:
        validate_profile(profile, snapshot, mode='charge')
        verified = True
        issue = None
    except RuntimeError as exc:
        verified, issue = False, str(exc)
    return {key: snapshot[key] for key in ('dtc', 'family', 'model', 'firmware', 'rated_bdc_w')} | {
        'firmware_words': snapshot['raw']['firmware'], 'control_verified': verified,
        'hold_verified': verified and profile['hold_test_passed'],
        'sleep_verified': verified and profile['sleep_test_passed'],
        'max_charge_w': profile['max_charge_w'] if verified else 0, 'issue': issue}


def u32(words):
    return (words[0] & 65535) << 16 | words[1] & 65535


def s16(value):
    return value - 65536 if value & 32768 else value


def s32(words):
    value = u32(words)
    return value - 4294967296 if value & 2147483648 else value


def ascii_words(words):
    return b''.join((struct.pack('>H', w) for w in words)).decode('ascii', errors='replace').rstrip('\x00')


class Modbus:
    def __init__(self, host, unit=3, port=502, allow_write=False, allow_legacy_reset=False, single_fc=6):
        self.host, self.unit, self.port = (host, unit, port)
        self.allow_write = allow_write
        self.allow_legacy_reset = allow_legacy_reset
        self.single_fc = single_fc
        self.transaction = 0

    @staticmethod
    def receive(sock, count):
        data = bytearray()
        while len(data) < count:
            chunk = sock.recv(count - len(data))
            if not chunk:
                raise ConnectionError('Incomplete Modbus response')
            data.extend(chunk)
        return bytes(data)

    def request(self, pdu):
        self.transaction = self.transaction + 1 & 65535
        header = struct.pack('>HHHB', self.transaction, 0, len(pdu) + 1, self.unit)
        with socket.create_connection((self.host, self.port), timeout=3) as sock:
            sock.settimeout(3)
            sock.sendall(header + pdu)
            tx, protocol, length, unit = struct.unpack('>HHHB', self.receive(sock, 7))
            if (tx, protocol, unit) != (self.transaction, 0, self.unit) or not 2 <= length <= 254:
                raise RuntimeError('Invalid Modbus response header')
            result = self.receive(sock, length - 1)
        if result[0] == pdu[0] | 128:
            raise RuntimeError(f'Modbus exception {result[1]} (FC {pdu[0]})')
        if result[0] != pdu[0]:
            raise RuntimeError('Unexpected function code')
        return result

    def read(self, address, count=1, fc=3):
        if fc not in (3, 4) or not 1 <= count <= 125:
            raise ValueError('Only FC3/FC4 reads are allowed')
        pdu = struct.pack('>BHH', fc, address, count)
        for attempt in range(2):
            try:
                result = self.request(pdu)
                received = result[1] if len(result) >= 2 else None
                if len(result) != count * 2 + 2 or received != count * 2:
                    raise RuntimeError('Unexpected register count: expected_bytes=' + str(count * 2)
                                       + ', reported_bytes=' + str(received)
                                       + ', response_bytes=' + str(len(result)))
                return list(struct.unpack('>' + 'H' * count, result[2:]))
            except (OSError, ConnectionError, RuntimeError) as exc:
                issue = 'Modbus read FC' + str(fc) + ' register=' + str(address) + ' count=' + str(count) + ': ' + str(exc)
                self.last_read_issue = issue
                if attempt == 1:
                    raise RuntimeError(issue + ' (2 attempts)') from exc
                self.read_retry_count = getattr(self, 'read_retry_count', 0) + 1
                time.sleep(0.15)

    def write(self, address, values):
        if not self.allow_write:
            raise RuntimeError('Read-only mode: writing blocked')
        allowed = {30100, 30407, 30408, 30409, 30410}
        if self.allow_legacy_reset:
            allowed.update((1092, 1102))
        if not values or any((address + i not in allowed for i in range(len(values)))):
            raise ValueError('Register is outside the VPP test allowlist')
        values = [v & 65535 for v in values]
        for offset, value in enumerate(values):
            register = address + offset
            if register in (1092, 1102) and value != 0:
                raise ValueError('Legacy preparation may only disable the existing request')
            if register in (30100, 30407, 30410) and value not in (0, 1):
                raise ValueError('Invalid enable value')
            if register == 30408 and value > 1440:
                raise ValueError('Invalid duration')
            if register == 30409 and (not -100 <= s16(value) <= 100):
                raise ValueError('Invalid percentage')
        if len(values) == 1 and self.single_fc == 6:
            pdu = struct.pack('>BHH', 6, address, values[0])
            expected = pdu
        else:
            pdu = struct.pack('>BHHB', 16, address, len(values), len(values) * 2)
            pdu += struct.pack('>' + 'H' * len(values), *values)
            expected = struct.pack('>BHH', 16, address, len(values))
        result = self.request(pdu)
        if result != expected:
            raise RuntimeError('Invalid write acknowledgement')
        if self.read(address, len(values)) != values:
            raise RuntimeError(f'Register {address}: write/readback mismatch')


def probe(client):
    blocks = [('firmware', 9, 6, 3), ('dtc', 30000, 1, 3), ('rated_bdc', 30026, 2, 3), ('protocol_version', 30099, 1, 3), ('authority', 30100, 1, 3), ('remote', 30407, 4, 3), ('schedule_count', 30411, 1, 3), ('applied', 30474, 1, 3), ('legacy_charge', 1090, 3, 3), ('legacy_slot1', 1100, 3, 3), ('battery', 1009, 6, 4), ('battery_vpp', 31200, 2, 4)]
    result = {'time': datetime.now(timezone.utc).isoformat(), 'host': client.host, 'raw': {}}
    for name, address, count, fc in blocks:
        result['raw'][name] = client.read(address, count, fc)
    raw = result['raw']
    result.update(firmware=ascii_words(raw['firmware'][:3]), dtc=raw['dtc'][0], protocol_version=raw['protocol_version'][0], rated_bdc_w=u32(raw['rated_bdc']) * 0.1, soc=raw['battery'][5], battery_dc_w=s32(raw['battery_vpp']) * 0.1, legacy_discharge_w=u32(raw['battery'][:2]) * 0.1, legacy_charge_w=u32(raw['battery'][2:4]) * 0.1)
    return result


def fresh_evcc(state, now=None, require_exclusive=False):
    now = now or datetime.now(timezone.utc)
    if state.get('optimizerAutomatic') not in ('off', 'none', False, ''):
        raise RuntimeError('EVCC automatic control must remain paused: competing writer')
    if require_exclusive:
        ensure_evcc_passive(state)
    if state.get('optimizer') is not True:
        raise RuntimeError('EVCC optimizer is disabled')
    optimization = state.get('evopt') or {}
    if (optimization.get('res') or {}).get('status') != 'Optimal':
        raise RuntimeError('No valid EVCC plan')
    stamp = datetime.fromisoformat(str(optimization.get('updated', '')).replace('Z', '+00:00'))
    if stamp.tzinfo is None or not -60 <= (now - stamp).total_seconds() <= 1200:
        raise RuntimeError('EVCC plan is stale or has an invalid timestamp')


def validate_profile(profile, snapshot, mode='hold'):
    if profile.get('charge_test_passed') is not True or profile.get('lease_expiry_passed') is not True:
        raise RuntimeError(f"DTC {snapshot['dtc']}: Familie erkannt, Steuerung noch nicht hardwaregeprüft; nur Beobachtung")
    if snapshot['dtc'] != profile.get('dtc') or snapshot['raw']['firmware'] != profile.get('firmware_words'):
        raise RuntimeError(f"DTC {snapshot['dtc']}: Firmware {snapshot['raw']['firmware']} weicht vom geprüften Profil ab")
    if snapshot['rated_bdc_w'] != profile.get('rated_bdc_w'):
        raise RuntimeError(f"DTC {snapshot['dtc']}: BDC {snapshot['rated_bdc_w']:g} W ist noch nicht geprüft")
    if mode == 'hold' and profile.get('hold_test_passed') is not True:
        raise RuntimeError('Entladesperre für dieses Geräteprofil noch nicht hardwaregeprüft')


def save(path, state):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(state, allow_nan=False), encoding='utf-8')
    os.replace(temporary, path)


class Controller:
    def __init__(self, client, state, persist, config, profile):
        self.client, self.state, self.persist = client, state, persist
        self.config, self.profile = config, profile
        self.cap = float(config['max_charge_w'])
        if not math.isfinite(self.cap) or not 100 <= self.cap <= 10000:
            raise ValueError('Ladegrenze muss zwischen 100 und 10000 W liegen')

    def store(self):
        self.persist(self.state)

    def set(self, address, value):
        if self.client.read(address) != [value & 65535]:
            self.client.write(address, [value])

    def release(self):
        if not self.state.get('owned'):
            return
        original = self.state['original']
        errors = []
        for address, value in [(30407, 0), (30100, 0), (30408, original[1]),
                               (30409, original[2]), (30410, original[3])]:
            try:
                self.set(address, value)
            except Exception as exc:
                errors.append(f'{address}: {exc}')
        if errors:
            raise RuntimeError('Freigabe unvollstaendig: ' + '; '.join(errors))
        self.state.update(owned=False, mode='normal', command=0, command_float=0)
        self.store()

    def fault(self, reason):
        # Persist the latch before cleanup: a killed process must not re-enable.
        self.state['fault'] = str(reason)
        self.store()
        self.release()

    def start(self, mode, target, now):
        snapshot = probe(self.client)
        validate_profile(self.profile, snapshot, mode=mode)
        raw = snapshot['raw']
        if raw['authority'] != [0] or raw['remote'][0] != 0:
            raise RuntimeError('Andere VPP-Steuerung ist aktiv')
        if raw['schedule_count'] != [0] or raw['legacy_slot1'][2] != 0:
            raise RuntimeError('Growatt-Zeitprogramm ist aktiv')
        if raw['remote'][3] not in (0, 1):
            raise RuntimeError('Unbekannte Netzladefreigabe')
        if max(snapshot['legacy_charge_w'], snapshot['legacy_discharge_w']) > 2000:
            # Ordinary takeover precondition: leave native operation in place,
            # keep the user's enable state, and retry on the next HA cycle.
            return False
        command = min(5, math.floor(target / self.profile['rated_bdc_w'] * 100)) if mode == 'charge' else 0
        self.state.update(owned=True, original=raw['remote'], mode=mode,
                          command=command, command_float=float(command), entered=now,
                          last_step=now, last_lease=now, bad_feedback=0)
        self.store()
        self.set(30407, 0)
        self.set(30408, 2)
        self.set(30409, command)
        self.set(30410, int(mode == 'charge'))
        self.set(30100, 1)
        self.set(30407, 1)
        return True

    def step(self, mode, target, measurement, now=None):
        now = time.time() if now is None else now
        soc, charge, discharge = (measurement[k] for k in ('soc', 'charge_w', 'discharge_w'))
        if not all(math.isfinite(v) for v in (soc, charge, discharge, target)):
            raise ValueError('Ungueltiger Messwert oder Sollwert')
        if not 0 <= soc <= 100 or not 0 <= target <= 10000:
            raise ValueError('Messwert oder Sollwert ausserhalb des Bereichs')
        if mode not in ('off', 'normal', 'hold', 'charge'):
            raise ValueError('Unbekannte Betriebsart')
        if mode == 'hold' and soc > self.config['min_soc'] and not self.profile.get('hold_test_passed'):
            raise RuntimeError('Entladesperre für dieses Geräteprofil noch nicht hardwaregeprüft')
        if mode == 'off':
            self.release()
            self.state.pop('fault', None)
            self.store()
            return 'Regelung aus: Eigenverbrauch'
        if self.state.get('fault'):
            raise RuntimeError('Verriegelt: ' + self.state['fault'])
        target = min(target, self.cap)
        if mode == 'charge' and (soc >= self.config['max_soc'] or target == 0):
            if not self.profile.get('hold_test_passed'):
                self.release()
                return ('Eigenverbrauch: Ladegrenze erreicht' if soc >= self.config['max_soc'] else
                        'Eigenverbrauch: kein Ladeauftrag')
            mode, target = 'hold', 0
        if mode == 'normal' or (mode == 'hold' and soc <= self.config['min_soc']):
            self.release()
            return 'Eigenverbrauch' if mode == 'normal' else 'Eigenverbrauch: Mindest-SoC'
        if not self.state.get('owned'):
            if not self.start(mode, target, now):
                return 'Bereit: warte auf Steuerungsuebernahme bei hoechstens 2 kW Batterieleistung'
            return 'Regelung startet'
        if not 0 <= now - self.state['last_step'] <= 50:
            raise RuntimeError('Steuerungsintervall unterbrochen')
        remote = self.client.read(30407, 4)
        expected = [1, 2, self.state['command'], int(self.state['mode'] == 'charge')]
        if self.client.read(30100) != [1] or remote != expected:
            raise RuntimeError('Freigabe abgelaufen oder Register fremd geaendert')
        if now - self.state['entered'] >= 10:
            if s16(self.client.read(30474)[0]) != self.state['command']:
                raise RuntimeError('Growatt hat den VPP-Sollwert nicht uebernommen')
            wrong = discharge > 300 or (self.state['mode'] == 'hold' and charge > 300)
            self.state['bad_feedback'] = self.state.get('bad_feedback', 0) + 1 if wrong else 0
            if self.state['bad_feedback'] >= 3 or charge > self.cap + 500:
                raise RuntimeError('Gemessene Batterieleistung folgt dem Sollwert nicht')
        if mode != self.state['mode']:
            self.set(30407, 0)
            self.set(30409, 0)
            self.set(30410, int(mode == 'charge'))
            self.state.update(mode=mode, command=0, command_float=0,
                              entered=now, last_step=now, bad_feedback=0)
            self.store()
            self.client.write(30408, [2])
            self.client.write(30407, [1])
            self.state['last_lease'] = now
            self.store()
            return 'Betriebsart gewechselt'
        if mode == 'charge' and now - self.state['entered'] >= 10:
            error = target - charge
            delta = 0 if abs(error) <= 100 else max(-5, min(5, error / self.profile['rated_bdc_w'] * 25))
            upper = min(100, math.floor(self.cap / self.profile['rated_bdc_w'] * 100))
            # Restrict feedforward as well as feedback when the target drops.
            upper = min(upper, math.ceil(target / self.profile['rated_bdc_w'] * 100))
            command_float = max(0, min(upper, self.state['command_float'] + delta))
            command = round(command_float)
            self.set(30409, command)
            self.state.update(command=command, command_float=command_float)
        if now - self.state['last_lease'] >= 25:
            # Re-send both volatile registers even if their readback is unchanged.
            self.client.write(30408, [2])
            self.client.write(30407, [1])
            self.state['last_lease'] = now
        self.state['last_step'] = now
        self.store()
        return 'Entladesperre' if mode == 'hold' else f'Laden: Ziel {target:.0f} W'



class PlanningUnavailable(RuntimeError):
    pass


def grid_power(evcc):
    grid = evcc.get('grid')
    value = grid.get('power') if isinstance(grid, dict) else evcc.get('gridPower')
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def recoverable_error(exc):
    return isinstance(exc, (PlanningUnavailable, OSError)) or str(exc).startswith('Modbus read FC')


def ensure_evcc_passive(evcc):
    automatic = evcc.get('optimizerAutomatic')
    if automatic is None:
        raise PlanningUnavailable('EVCC-Steuerzustand noch nicht verfuegbar')
    if automatic not in ('off', 'none', False, ''):
        raise RuntimeError('EVCC steuert die Batterie selbst: HA-Steuerung gesperrt')
    # EVCC omits an unset optional price limit after restart. BatteryUnknown is
    # its untouched runtime default, not a request to control the inverter.
    if evcc.get('batteryGridChargeLimit') is not None or evcc.get('batteryGridChargeActive') is True:
        raise RuntimeError('Andere EVCC-Netzladesteuerung ist aktiv')
    if evcc.get('batteryGridDischargeActive') is True or evcc.get('batteryGridDischargeLimit') is not None:
        raise RuntimeError('Andere EVCC-Netzentladesteuerung ist aktiv')
    control = evcc.get('batteryDischargeControl')
    mode = evcc.get('batteryMode')
    if control is None or mode is None:
        raise PlanningUnavailable('EVCC-Batteriesteuerzustand noch nicht verfuegbar')
    if control is not False or mode not in ('normal', 'unknown'):
        raise RuntimeError('Andere EVCC-Batteriesteuerung ist aktiv')
    if evcc.get('batteryModeExternal', 'unknown') not in ('unknown', 'normal'):
        raise RuntimeError('Externe EVCC-Batteriesteuerung ist aktiv')


def record_control(path, state, result, evcc, requested, device_name):
    now = time.time()
    batteries = (evcc.get('battery') or {}).get('devices') or []
    device = next((b for b in batteries if b.get('name') == device_name), {})
    row = dict(time=datetime.fromtimestamp(now, timezone.utc).isoformat(), requested=requested,
               mode=result.get('mode'), ok=result.get('ok'), status=result.get('status'),
               stop_required=result.get('stop_required', True), recoverable=result.get('recoverable', False),
               pv_w=evcc.get('pvPower'), grid_w=grid_power(evcc),
               suggestion=device.get('suggestion'), plan_updated=(evcc.get('evopt') or {}).get('updated'),
               soc=result.get('soc'), charge_w=result.get('charge_w'), discharge_w=result.get('discharge_w'),
               command=state.get('command'), owned=state.get('owned', False),
               sleep=state.get('night_sleep_owned', False), version=result.get('control_version'))
    signature = json.dumps([row[k] for k in ('requested', 'mode', 'ok', 'status', 'stop_required')], ensure_ascii=False)
    if signature == state.get('audit_signature') and now-state.get('audit_at', 0) < 60:
        return
    try:
        log = path.with_name('growatt_vpp_native_events.jsonl')
        if log.exists() and log.stat().st_size > 5_000_000:
            os.replace(log, log.with_suffix('.previous.jsonl'))
        with log.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(row, allow_nan=False, ensure_ascii=False) + '\n')
        state.update(audit_signature=signature, audit_at=now)
        save(path, state)
    except (OSError, ValueError, TypeError) as exc:
        result['audit_error'] = str(exc)


def desired(mode, target, evcc, device, now=None):
    if mode in ('off', 'normal'):
        return mode, target
    ensure_evcc_passive(evcc)
    if mode != 'evcc':
        return mode, target
    try:
        fresh_evcc(evcc, now=now, require_exclusive=True)
        devices = [d for d in (evcc.get('battery') or {}).get('devices', []) if d.get('name') == device]
        suggestion = devices[0].get('suggestion') if len(devices) == 1 else None
        if not suggestion or suggestion.get('action') not in ('normal', 'hold', 'holddischarge', 'charge'):
            raise ValueError('Keine eindeutige EVCC-Empfehlung')
        power = float(suggestion.get('charge', 0))
        if not math.isfinite(power) or power < -1e-6:
            raise ValueError('Ungueltige EVCC-Ladeleistung')
        action = suggestion['action']
        return ('hold' if action in ('hold', 'holddischarge') else action), min(10000, max(0, power))
    except (ValueError, TypeError, KeyError, RuntimeError) as exc:
        raise PlanningUnavailable('EVCC-Empfehlung nicht verfuegbar: ' + str(exc)) from exc



"""SPA standby control with persisted ownership. Not a hardware watchdog or protection override."""
import math
import struct
import time
from datetime import datetime, timezone



def next_charge_time(evcc, device, now):
    """Only the identified single battery; optimizer energies are Wh per slot."""
    opt = evcc['evopt']
    details = opt.get('details') or {}
    batteries = details.get('batteryDetails') or []
    results = (opt.get('res') or {}).get('batteries') or []
    if len(batteries) != 1 or batteries[0].get('name') != device or len(results) != 1:
        raise ValueError('Speicherregelung: Batterie im Ladeplan nicht eindeutig')
    times = details.get('timestamp') or []
    powers = results[0].get('charging_power') or []
    durations = ((opt.get('req') or {}).get('time_series') or {}).get('dt') or []
    if not times or len(times) != len(powers) or len(times) != len(durations):
        raise ValueError('Speicherregelung: unvollstaendiger Ladeplan')
    future = []
    for index, (stamp, energy, duration) in enumerate(zip(times, powers, durations)):
        dt = datetime.fromisoformat(str(stamp).replace('Z', '+00:00'))
        if dt.tzinfo is None:
            raise ValueError('Ladeplan ohne Zeitzone')
        energy, duration = float(energy), float(duration)
        # Optimizer floating-point residuals around zero are not discharge.
        # Tolerance is one millionth Wh per slot, far below the 0.1 Wh
        # threshold used to recognize a charging task.
        if not math.isfinite(energy) or not math.isfinite(duration) or energy < -1e-6 or not 0 < duration <= 86400:
            raise ValueError(f'Ungueltiger Ladeplanwert: Slot {index}, Zeit {stamp}, Energie {energy!r} Wh, Dauer {duration!r} s')
        energy = max(0.0, energy)
        if energy > .1 and dt.timestamp() + duration > now:
            future.append(dt.timestamp())
    return min(future) if future else None


class NightGuard:
    def __init__(self, client, controller, state, persist, device):
        self.client, self.controller, self.state = client, controller, state
        self.persist, self.device = persist, device

    def store(self):
        self.persist(self.state)

    def switch(self, value):
        if value == 0 and not self.controller.profile.get('sleep_test_passed', False):
            raise RuntimeError('Ruhemodus für dieses Geräteprofil noch nicht hardwaregeprüft')
        if value not in (0, 1) or self.client.host != self.client.expected_host or self.client.unit != self.client.expected_unit or not self.client.allow_write:
            raise RuntimeError('Speicherregelung: WR-Schalten nicht freigegeben')
        payload = struct.pack('>BHH', 6, 0, value)
        last_error = None
        for _ in range(2):
            try:
                if self.client.request(payload) != payload:
                    raise RuntimeError('Keine WR-Schaltbestaetigung')
                if self.client.read(0) != [value]:
                    raise RuntimeError('WR-Schaltwert nicht bestaetigt')
                return
            except Exception as exc:
                last_error = exc
        raise RuntimeError('WR-Schalten fehlgeschlagen: ' + str(last_error))

    def wake(self, reason, now=None):
        now = time.time() if now is None else now
        if not self.state.get('night_sleep_owned'):
            return False
        # Ownership remains persisted until an ON write and readback succeed.
        self.switch(1)
        self.state.update(night_sleep_owned=False, night_waking_since=now,
                          night_awake_until=now + 180, night_reason=reason)
        self.store()
        return True

    def evaluate(self, requested, mode, target, measurement, evcc, now):
        soc = measurement['soc']
        if requested != 'evcc':
            self.wake('Regelung aus oder manuelle Betriebsart', now)
            return None
        if self.state.get('fault'):
            self.wake('Fehlerruecknahme', now)
            raise RuntimeError('Speicherregelung verriegelt: ' + str(self.state['fault']))
        previous = self.state.get('night_last_seen', now)
        self.state['night_last_seen'] = now
        if self.state.get('night_sleep_owned') and not 0 <= now - previous <= 45:
            self.wake('Steuerungsunterbrechung', now)
            self.controller.release()
            self.store()
        try:
            pv = float(evcc['pvPower'])
            if not math.isfinite(pv) or pv < -100:
                raise ValueError('ungueltige PV-Leistung')
            upcoming = next_charge_time(evcc, self.device, now)
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            raise PlanningUnavailable('EVCC-Ladeplan nicht verfuegbar: ' + str(exc)) from exc
        self.state['night_next_charge'] = upcoming
        # 90 seconds covers the observed ~60-second self-test plus the 10s cycle.
        imminent = upcoming is not None and upcoming <= now + 90
        charging = mode == 'charge' and target > 0
        # A real charge/PV task ends the post-protection parking latch.
        if charging or pv > 50:
            self.state['night_park_after_recovery'] = False
        if soc <= 9:
            self.state['night_reserve_recovery'] = True
        # Let the inverter finish its native protection charge. Do not interrupt
        # it merely because rounded SOC reaches 13 while charging still flows.
        if self.state.get('night_reserve_recovery') and soc >= 13 and measurement['charge_w'] < 100:
            self.state['night_reserve_recovery'] = False
            if not charging and pv <= 50:
                self.state['night_park_after_recovery'] = True
        recovery = self.state.get('night_reserve_recovery', False)
        discharge_requested = (mode == 'normal' and soc > 10
                               and self.state.get('standby_kind') == 'hold'
                               and not self.state.get('night_park_after_recovery', False))
        must_wake = soc <= 9 or charging or imminent or pv > 50 or recovery or discharge_requested
        if must_wake:
            reason = ('9-%-Reserve' if soc <= 9 else 'Reserve-Nachladung' if recovery else
                      'Ladeanforderung' if charging else 'Ladebeginn in <=90 s' if imminent else
                      'Entladung von EVCC freigegeben' if discharge_requested else 'PV vorhanden')
            self.wake(reason, now)
        switch = self.client.read(0)[0]
        status = self.client.read(31000, 9, 4)
        if status[5:9] != [0, 0, 0, 0]:
            self.wake('WR-Fehler oder Warnung', now)
            raise RuntimeError('Speicherregelung: WR meldet Fehler/Warnung')
        if self.state.get('night_sleep_owned'):
            if switch != 0:
                self.state.update(night_sleep_owned=False, night_awake_until=now+180,
                                  night_waking_since=now, night_reason='WR selbst aufgewacht')
                self.store()
                return 'WR selbst aufgewacht; Bereitschaft pruefen'
            self.store()
            return ('Energie reserviert: Ruhemodus bis EVCC-Freigabe, PV oder Ladebeginn'
                    if self.state.get('standby_kind') == 'hold' else
                    'Ruhemodus: WR aus; Aufwecken bei 9 %, PV oder Ladebeginn')
        if self.state.get('night_waking_since') is not None:
            if status[0] not in self.controller.profile.get('ready_states', (6,)):
                if now - self.state['night_waking_since'] > 180:
                    raise RuntimeError('WR nach Aufwecken nicht betriebsbereit')
                self.store()
                return 'WR wacht auf: Selbsttest / Netzfreigabe'
            self.state.pop('night_waking_since', None)
            self.store()
        if switch != 1:
            return 'WR extern ausgeschaltet; Automatik wartet'
        # VPP hold=0 also blocks native PV charging on this inverter.
        # Release it in sunshine. Release a charge cap too if it causes export.
        if pv > 50:
            self.state['pv_present_until'] = now + 120
        pv_present = pv > 50 or now < self.state.get('pv_present_until', 0)
        grid = grid_power(evcc)
        exporting = isinstance(grid, (int, float)) and math.isfinite(grid) and grid < -150
        priority = pv_present and (mode == 'hold' or (pv > 50 and exporting)
                                  or now < self.state.get('pv_priority_until', 0))
        if priority and soc < self.controller.config['max_soc']:
            if pv > 50 and (mode == 'hold' or exporting):
                self.state['pv_priority_until'] = now + 120
            self.controller.release()
            self.store()
            return 'PV-Laden freigegeben: Eigenverbrauch, keine VPP-Begrenzung'
        if recovery and not charging:
            self.controller.release()
            self.store()
            return 'WR ein: Reserve-Nachladung freigegeben bis 13 %'
        park_after_recovery = self.state.get('night_park_after_recovery', False)
        can_sleep = (soc > 9 and (soc <= 10 or park_after_recovery or mode == 'hold') and not must_wake
                     and measurement['charge_w'] < 100
                     and now >= self.state.get('night_awake_until', 0))
        if can_sleep:
            if not self.controller.profile.get('sleep_test_passed', False):
                self.controller.release()
                self.store()
                return 'Ruhemodus für dieses Geräteprofil noch nicht hardwaregeprüft; WR bleibt wach'
            self.controller.release()
            if self.client.read(30000) != [self.controller.profile['dtc']] or self.client.read(9, 6) != self.controller.profile['firmware_words']:
                raise RuntimeError('Speicherregelung: Hardware/Firmware geaendert')
            if self.client.read(30155) != [0]:
                raise RuntimeError('Speicherregelung nur mit deaktiviertem EPS')
            if self.client.read(30100) != [0] or self.client.read(30407)[0] != 0:
                raise RuntimeError('Speicherregelung: andere VPP-Steuerung aktiv')
            slots = self.client.read(1100, 9)
            if any(slots[i] != 0 for i in (2,5,8)) or self.client.read(30411) != [0]:
                raise RuntimeError('Speicherregelung: Zeitprogramm aktiv')
            hold_sleep = mode == 'hold' and soc > 10 and not park_after_recovery
            self.state.update(standby_kind='hold' if hold_sleep else 'reserve',
                              night_sleep_owned=True, night_sleep_since=now,
                              night_reason='EVCC reserviert Energie' if hold_sleep else
                              'Schutzladung beendet; warten auf Auftrag' if park_after_recovery else
                              '10 %, keine PV-/Ladeanforderung', night_last_seen=now)
            self.store()
            self.switch(0)
            return ('Energie reserviert: WR im Ruhemodus' if hold_sleep else
                    'Ruhemodus: Schutzladung beendet; WR aus' if park_after_recovery else
                    'Ruhemodus: WR ausgeschaltet bei 10 %')
        if mode == 'normal' and not must_wake and soc > 10 and not park_after_recovery:
            self.controller.release()
            self.store()
            return 'Eigenverbrauch: Entladung von EVCC freigegeben'
        if park_after_recovery and not must_wake:
            self.controller.release()
            self.store()
            return 'Schutzladung beendet; kurze Mindestlaufzeit vor Ruhemodus'
        self.store()
        return None


def check_legacy(root):
    """Called under the original lock, before any native control I/O."""
    path = root / 'growatt_vpp_state.json'
    if path.exists():
        legacy = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(legacy, dict) or legacy.get('owned') or legacy.get('night_sleep_owned'):
            raise RuntimeError('Alte Regelung besitzt den WR noch; Migration nicht abgeschlossen')


def run(mode, target, config, root, sensor_values=None):
    import fcntl
    with (root / 'growatt_vpp_state.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        check_legacy(root)
        path = root / 'growatt_vpp_native_state.json'
        state = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        profile = {}
        client = Modbus(config['host'], unit=config['unit'], port=config['port'], allow_write=True)
        client.expected_host, client.expected_unit = config['host'], config['unit']
        controller = Controller(client, state, lambda s: save(path, s), config, profile)
        guard = NightGuard(client, controller, state, lambda s: save(path, s), config['device'])
        requested = mode
        result = {'ok': False, 'mode': mode, 'control_version': '2026-11-28.4', 'stop_required': False}
        evcc = {}
        try:
            identity = read_identity(client)
            profile = profile_for(identity)
            controller.profile = profile
            controller.cap = min(controller.cap, profile['max_charge_w'])
            result['hardware'] = hardware_details(identity)
            if mode not in ('off', 'normal'):
                validate_profile(profile, identity, mode='charge')
            now = time.time()
            previous = state.get('control_last_seen', state.get('night_last_seen', state.get('last_step')))
            state['control_last_seen'] = now
            controller.store()
            evcc = {}
            if mode in ('off', 'normal'):
                guard.wake('Regelung ausgeschaltet' if mode == 'off' else 'Eigenverbrauch ausgewaehlt', now)
                controller.release()
                state.pop('fault', None)
                controller.store()
                mode = requested
            else:
                if previous is not None and not 0 <= now - previous <= 45:
                    # A restarted HA must not reuse an old VPP command or leave
                    # an owned software stop unattended while EVCC starts up.
                    guard.wake('Steuerung wieder verfuegbar', now)
                    controller.release()
                    state['night_last_seen'] = now
                    state.setdefault('resume_until', now + 120)
                    controller.store()
                try:
                    try:
                        with urlopen(config['evcc_url'], timeout=4) as response:
                            evcc = json.load(response)
                        if not isinstance(evcc, dict):
                            raise ValueError('Antwort ist kein Objekt')
                    except (OSError, ValueError, TypeError) as exc:
                        raise PlanningUnavailable('EVCC-Daten nicht verfuegbar: ' + str(exc)) from exc
                    if sensor_values:
                        evcc.update(sensor_values)
                    mode, target = desired(mode, target, evcc, config['device'])
                except Exception:
                    if now < state.get('resume_until', 0) and not state.get('fault'):
                        state['night_last_seen'] = now
                        controller.store()
                        result.update(ok=True, status='Wiederanlauf: warte auf gueltige EVCC-Daten',
                                      night_sleep=False, read_retry_count=getattr(client, 'read_retry_count', 0))
                        return result
                    raise
                state.pop('resume_until', None)
            legacy = client.read(1009, 6, 4)
            measurement = dict(soc=legacy[5], charge_w=u32(legacy[2:4]) * .1,
                               discharge_w=u32(legacy[:2]) * .1)
            if not all(math.isfinite(v) for v in measurement.values()):
                raise ValueError('Ungueltige Batterie-Messung')
            if not 0 <= measurement['soc'] <= 100:
                raise ValueError('Ungueltiger Batterie-SoC')
            result.update(measurement)
            result['dc_w'] = s32(client.read(31200, 2, 4)) * .1
            night_status = guard.evaluate(requested, mode, target, measurement, evcc, now)
            result['status'] = night_status if night_status is not None else controller.step(mode, target, measurement)
            result.update(ok=True, mode=mode, command=state.get('command', 0),
                          owned=state.get('owned', False), target_w=min(target, controller.cap),
                          night_sleep=state.get('night_sleep_owned', False),
                          night_waking=state.get('night_waking_since') is not None,
                          night_reason=state.get('night_reason', ''),
                          night_next_charge=state.get('night_next_charge'))
        except Exception as exc:
            recoverable = recoverable_error(exc) and not state.get('fault')
            result.update(status=str(exc), recoverable=recoverable, stop_required=not recoverable)
            cleanup_errors = []
            try:
                guard.wake('Steuerung wartet: Eigenverbrauch wiederherstellen')
            except Exception as cleanup:
                cleanup_errors.append('WR-Aufwecken fehlgeschlagen: ' + str(cleanup))
            try:
                if recoverable:
                    controller.release()
                    state.update(last_recoverable_error=str(exc), last_recoverable_at=time.time())
                    controller.store()
                else:
                    controller.fault(exc)
            except Exception as cleanup:
                cleanup_errors.append('Freigabe-Ruecknahme fehlgeschlagen: ' + str(cleanup))
            if recoverable:
                result['status'] = ('Verbindung gestoert; Wiederherstellung wird wiederholt' if cleanup_errors else
                                    'Automatik wartet; Eigenverbrauch freigegeben: ' + str(exc))
            if cleanup_errors:
                result['status'] += '; ' + '; '.join(cleanup_errors)
        finally:
            try:
                record_control(path, state, result, evcc, requested, config['device'])
            except Exception as audit_exc:
                result['audit_error'] = str(audit_exc)
        result['read_retry_count'] = getattr(client, 'read_retry_count', 0)
        if getattr(client, 'last_read_issue', None):
            result['last_read_issue'] = client.last_read_issue
            state['last_read_issue'] = client.last_read_issue
            state['last_read_issue_at'] = time.time()
            save(path, state)
        return result

