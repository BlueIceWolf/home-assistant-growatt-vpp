# Herkunft, Register und Änderungen

## Herkunft

Direkt aus HA gesicherte Laufzeitdatei `growatt_vpp_runtime.py`, Version 2026-11-28.4. SHA-256:

`0673c494f1bfbb9b58cfc8050de881e535d89430bbd91aa9e02c0d3926aacc02`

Identisch mit dem damaligen Archiv `growatt_vpp_runtime_dauerbetrieb.py`. Die historische Datei mit dem kürzeren Namen `growatt_vpp_runtime.py` im alten Projektordner ist ein früherer Stand und wurde nicht als Portierungsgrundlage verwendet. Nachweise vom 23.–28.11.2026 enthalten Probe, begrenzten Ladeversuch, Haltversuch, beobachteten Leaseablauf und Installationsprotokolle. Diese anlagenspezifischen Originale sind lokal gesichert und werden nicht in dieses Repository übertragen.

## Tatsächlich verwendete Register

Adressen entsprechen dem Originalcode (keine zusätzliche 1-basierte Umrechnung).

| FC | Adresse | Bedeutung im übernommenen Code |
|---|---:|---|
| 3 | 9–14 | Firmwarekennung als sechs Wörter |
| 3 | 30000 | DTC zur automatischen Familienerkennung |
| 3 | 30026–30027 | BDC-Nennleistung, unsigned 32-bit × 0,1 W |
| 3 | 30099 | VPP-Protokollversion, Diagnose |
| 3 / 6 | 30100 | Steuerungsautorität |
| 3 | 30155 | EPS-Status, muss vor Ruhemodus 0 sein |
| 3 / 6 | 30407 | VPP-Freigabe |
| 3 / 6 | 30408 | Freigabedauer, 2 Minuten |
| 3 / 6 | 30409 | Leistungsvorgabe in Prozent, vorzeichenbehaftet |
| 3 / 6 | 30410 | Netzladefreigabe |
| 3 | 30411 | Aktive VPP-Zeitprogramme |
| 3 | 30474 | Übernommener VPP-Sollwert |
| 4 | 1009–1014 | AC-Entladung, AC-Ladung jeweils unsigned 32-bit × 0,1 W; SoC in Wort 6 |
| 4 | 31200–31201 | Batterie-DC-Leistung, signed 32-bit × 0,1 W |
| 4 | 31217 | Batterie-SoC aus dem gemeinsamen VPP-Bereich |
| 4 | 31000–31008 | WR-Zustand, Warnungen und Fehler |
| 3 / 6 | 0 | WR-Software-Stopp / Aufwecken; getrennte geprüfte NightGuard-Funktion |
| 3 | 1090–1092, 1100–1108 | Alte Vorgaben/Zeitfenster nur prüfen; im Regelbetrieb nicht umschreiben |

FC16-Unterstützung bleibt im originalen Client erhalten; Einzelbefehle verwenden wie bisher FC6 mit Bestätigung und Rücklesen. Die Legacy-Leistungswerte 1009–1014 werden ausschließlich für SPA/SPH TL3 BH-UP dekodiert. Andere erkannte Familien verwenden lesend den gemeinsamen VPP-Bereich, soweit das Gerät ihn anbietet.

## Familienprofile seit 0.1.5

Die DTC-Zuordnung stammt aus Growatt VPP V2.01, Tabelle 3-1. Erkennung und Schreibfreigabe sind getrennt. Das ursprüngliche SPA-Profil bleibt erhalten; ein SPH-TL3-BH-UP-Profil mit identischen Firmwarewörtern und 10-kW-BDC erhält ausschließlich die belegten Ladefunktionen bis 500 W. Der einminütige Ladeversuch endete nach rund 60 Sekunden; nach etwa 65 Sekunden zeigte die DC-Messung wieder den Ausgangszustand. Die Testregister wurden vollständig zurückgesetzt.

Die separate VPP-Entladesperre bleibt im SPH-Profil gesperrt. Der WR-Ruhemodus ist seit 0.1.6 freigegeben: Ein späterer Test bei 10 % SoC bestätigte Software-Stopp über Register 0, rund 10,6 Sekunden mit ausgeschaltetem WR und gemeldeter DC-Leistung 0 W. Nach dem Einschalten kehrte das Gerät in rund 74 Sekunden fehlerfrei in den ursprünglichen Zustand 6 zurück. VPP-Register blieben unverändert. Der vollständige natürliche 9→13-%-Zyklus wurde an diesem SPH nicht als Langzeittest nachgewiesen; die Zustandsübergänge sind offline geprüft. Die Bereitschaftszustände 5 und 6 werden profiliert behandelt; eine ausgelesene 5 allein wird nicht als Hardwarefehler ausgegeben.

Weitere dokumentierte Familien erhalten Erkennung und VPP-Diagnose. Unbekannte Kennungen, abweichende Firmware und andere BDC-Nennleistungen erhalten keine Schreibfreigabe. Profil- und Fähigkeitsdaten stehen in den Attributen des Statussensors und ohne Verbindungsadressen in der Diagnose.

## Was übernommen wurde

Modbus-Framing und Lesewiederholung, Controller-Regelalgorithmus, Hardwareprofil, Fehlersperre, EVCC-Prüfungen, 9/10/13-%-Reserve, 50-W-PV-Schwelle, 120-s-PV-Überbrückung, Vorlauf 90 s, Mindestwachzeit 180 s, Leaseerneuerung 25 s, Wartegrenze vor Übernahme 2 kW, Laderampe und Leistungsrückmeldung.

## Was sich für HA geändert hat

- Konfiguration kommt aus Config Entry/Optionen anstelle eingebetteter IP-Adressen; der Port wird jetzt durchgereicht.
- Einstieg erhält Konfiguration und HA-Konfigurationsverzeichnis als Argumente. Kein CLI-/Shell-Einstieg.
- Native Besitz-/Auditdateien heißen `growatt_vpp_native_state.json` und `growatt_vpp_native_events.jsonl`. Gemeinsamer Legacy-Lock und Prüfung alter Besitzdaten vor jedem nativen Regelungslauf.
- Die frühere feste Host-/Unit-Sperre der Nachtfunktion wird an die ausgewählte und vor Aktivierung verifizierte Verbindung gebunden. Geräte-/Firmware- und EPS-Prüfungen bleiben bestehen. Ruhefreigaben werden separat je Geräteprofil geführt.
- Audit ordnet die gewählte EVCC-Batterie zu; der alte feste Gerätename entfällt.
- Optional gewählte HA-Netz-/PV-Sensoren ersetzen nur die entsprechenden EVCC-Eingangswerte. Einheiten, Endlichkeit und letzte Meldung werden geprüft; älter als 30 Sekunden wird abgewiesen. Unveränderte, erneut gemeldete Werte gelten als frisch.
- Native Aktivierung erfolgt explizit und wird nicht wiederhergestellt. Bei Übernahme einer bestehenden Skriptregelung müssen alte Automation und alter Freigabehelfer aus sein. Neuinstallationen benötigen diese Entitäten und eine Migrationsbestätigung nicht. Vorhandene alte Laufzeitdateien und Besitzdaten werden auch bei gewählter Neuinstallation geprüft.
- Coordinator, Entitäten, Lifecycle, Migrationssperre und bereinigte Diagnose sind neu.
- Seit 0.1.2 sucht die Einrichtung EVCC über dessen `_http._tcp.local.`-Ankündigung mit EVCC-Instanznamen. Gefundene Adressen werden per GET auf `/api/state` geprüft. Die Batteriekennung stammt aus `battery.devices`; mehrere Instanzen und Speicher erfordern eine Auswahl. Die Erkennung verwendet HA-Zeroconf und führt keine Subnetz- oder Portsuche aus. Manuelle Adressen bleiben möglich.

## Verbleibende Validierung

Offline-Tests sind kein Hardware-Abnahmetest. Vor produktiver Umschaltung: aktuelle HA-Dateien vollständig sichern, Linux-/HA-Start und Entladen prüfen, tatsächliche Sperrentitäten auswählen, Hardwareprofil aktuell auslesen und Rückgabe/Neustart zunächst ohne aktive zweite Regelung prüfen. Kein neuer 10-kW-Versuch, kein unabhängiger Hardware-Watchdog und keine Freigabe anderer Firmwarestände wurden behauptet.
