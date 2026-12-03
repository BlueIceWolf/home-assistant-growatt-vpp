# Growatt VPP für Home Assistant

Native Custom Integration der bestehenden SPA-/EVCC-Regelung. Entwicklungsstand **0.1.0**, noch keine produktive Umschaltung auf die native Integration durchgeführt.

Die zuvor installierte Laufzeitversion 2026-11-28.4 wurde direkt aus Home Assistant gesichert und stimmt per SHA-256 mit dem archivierten Dauerbetriebsstand überein. EVCC erstellt den Plan; Home Assistant führt ihn über Modbus aus. Kein eigener Preisoptimierer, kein Shell-Aufruf und kein separater Dienst nötig.

## Unterstütztes Profil

**Growatt SPA 10000TL3 BH-UP**, DTC **3725**, Firmware-Wörter `[22849,12590,12288,23108,16705,8]`, BDC-Nennleistung **10000 W**. Dokumentierte Firmware: YA1.0 / YBAB030308 / ZDAA-0008. Andere Growatt-Modelle und Firmwarestände sind nicht freigegeben. Verbindung: Modbus TCP zu einem TCP/RTU-Gateway; kein rohes RTU-over-TCP und kein direktes USB/RS485.

Die damaligen Hardwareversuche bestätigten begrenztes Laden bis 1000 W, Halten und Ablauf der VPP-Freigabe. Sie validieren weder eine 10-kW-Ladung noch den gesamten nativen Port. WR und BMS bestimmen die tatsächlich erlaubte Leistung; die Integration ersetzt deren Schutzfunktionen nicht.

## Funktionen

- Config Flow und Options Flow für Host, Port, Geräteadresse, EVCC-URL und Batterieauswahl.
- Originale Betriebsarten Eigenverbrauch, EVCC-Empfehlung, Entladesperre und Laden.
- Adaptive Laderampe, Rücklesen aller Schreibwerte, Fremdsteuerungserkennung und Fehlerverriegelung.
- EVCC-Halteempfehlungen reservieren Energie. PV-Vorrang gibt native PV-Ladung frei.
- Originale Ruhe-/Reservelogik bei 10 %, Aufwecken bei 9 %, Schutzladung bis 13 % und Vorlauf vor geplanten Ladezeiten.
- Native Sensoren für SoC, Lade-/Entladeleistung, DC-Leistung, Sollwert und Status; Freigabeschalter, Betriebsartauswahl und Ladeziel.
- Optionale HA-Sensoren für Netz und PV in W oder kW. Netzvorzeichen: positiv Bezug, negativ Einspeisung. Ohne Auswahl stammen diese Werte aus EVCC. SoC und Batterierückmeldung kommen weiterhin direkt aus Modbus.
- Zehn-Sekunden-Zyklus unabhängig davon, ob Messentitäten aktiviert sind. Netzwerk- und Dateioperationen laufen außerhalb des HA-Ereignisloops.

Entladen erfolgt im nativen Eigenverbrauchsbetrieb. Es gibt keine hinzugefügte aktive Watt-Entladevorgabe. Reserve, Regelintervall, Totband und Rampenparameter bleiben wie im geprüften Original; nur Ladeobergrenze und oberer Lade-SoC sind einstellbar. Der obere SoC begrenzt angefordertes Netzladen, nicht die native PV-Ladung.

## Installation

Home Assistant **2026.12 oder neuer**. Für ältere Versionen wurde der native Port nicht geprüft.

1. Über HACS dieses Repository als benutzerdefiniertes Repository, Kategorie **Integration**, hinzufügen; alternativ `custom_components/growatt_vpp` in das gleichnamige HA-Verzeichnis kopieren.
2. HA neu starten und **Einstellungen → Geräte & Dienste → Integration hinzufügen → Growatt VPP (SPA)** öffnen.
3. Modbus-Verbindung und vollständige EVCC-Status-URL eintragen. Im bisherigen Aufbau lautet der Batteriename `db:2`; bei anderer Konfiguration den tatsächlichen Namen aus der API verwenden.
4. Zunächst ohne Schreibfreigabe beobachten. Installation, Auswahl einer Betriebsart und Eintragen von Verbindungsdaten aktivieren keine Regelung.

Die erste Einrichtung prüft die Eingaben lokal; die erste reine Leseabfrage erfolgt beim Einrichten des Coordinators. Bei fehlender Verbindung versucht HA das Setup erneut. Vor jeder expliziten Aktivierung wird zusätzlich das Geräte-/Firmwareprofil gelesen und geprüft.

**Vor einer aktiven Übernahme unbedingt [MIGRATION.md](MIGRATION.md) durchführen.** Bisherige Automation, Helfer und Dateien bleiben durch die Installation unverändert.

## Grenzen der Ausfallsicherheit

Die VPP-Freigabe wird mit zwei Minuten programmiert und alle 25 Sekunden erneuert. Der getrennte WR-Software-Stopp in Register 0 besitzt dagegen **keinen unabhängigen Ablauf- oder Aufweck-Timer**. Bei vollständigem HA-/Modbus-Ausfall kann der schlafende WR nicht durch diese Software aufgeweckt werden. Dieser Port erfindet keine Hardware-Watchdog-Garantie.

Nach HA-Neustart, Neuladen und Optionsänderungen bleibt die native Freigabe aus. Persistierte eigene Steuerung wird, sofern die Migrationssperren weiterhin erfüllt sind, zuerst zurückgegeben. Dies ist eine bewusste Änderung gegenüber der alten Wiederherstellung des Freigabehelfers.

Bei wieder eingeschalteter alter Automation oder fehlenden Sperrentitäten stoppt der native Port seine Schreibzugriffe. Solange ein konkurrierender Schreiber aktiv sein könnte, erzwingt er keine Freigaberücknahme. Dadurch kann eine Rücknahme des eigenen Ruhemodus ebenfalls eine manuelle Klärung erfordern. Der gemeinsame Dateilock verhindert überlappende Aufrufe des bekannten alten Skripts, aber keine externen Modbus-Schreiber.

## Entwicklung und Tests

```bash
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests -v
```

Die Tests verwenden simulierte Modbus- und EVCC-Antworten; echte Netzwerkverbindungen sind in den Regelungs- und HA-Tests gesperrt. Tests gegen echte Hardware sind kein Teil dieses Befehls. Native HA-Tests verwenden die echten Home-Assistant-Klassen. Der Linux-Dateilock wird unter Windows ausschließlich in den Offline-Regelungstests ersetzt. Ein Linux-Starttest bleibt vor Produktionsfreigabe erforderlich.

Weitere Einzelheiten: [PORTIERUNG.md](PORTIERUNG.md), [MIGRATION.md](MIGRATION.md).

Referenzen für die HA-Struktur: [DataUpdateCoordinator](https://contributors.home-assistant.io/core/integrations/fetching-data/), [Config Flow](https://contributors.home-assistant.io/core/integrations/config-flow/), [Options Flow](https://contributors.home-assistant.io/core/integrations/options-flow/).
