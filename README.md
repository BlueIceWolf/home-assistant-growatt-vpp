# Growatt VPP für Home Assistant

Lokale Batteriesteuerung für den Growatt SPA über Modbus und den EVCC-Optimizer. EVCC erstellt den Ladeplan; die Integration steuert Ladeleistung, Energiereservierung und Eigenverbrauch.

**Status:** Experimentelle Version 0.1.1.

## Voraussetzungen

- Home Assistant ab 2026.12
- Growatt SPA 10000TL3 BH-UP mit DTC 3725 und Firmware YA1.0 / YBAB030308 / ZDAA-0008
- Modbus-TCP-Verbindung, beispielsweise über ein TCP/RTU-Gateway
- EVCC mit aktiviertem Optimizer und erreichbarer Status-API

Andere Geräte- und Firmwareprofile werden derzeit nicht unterstützt.

## Funktionen

- Grafische Einrichtung von Modbus-Verbindung, EVCC-Anbindung und Sensoren
- Eigenverbrauch, EVCC-Empfehlung, Entladesperre und manuelles Laden
- Einstellbare Ladeobergrenze und oberer SoC für Netzladen
- PV-Vorrang und Energiereservierung nach EVCC-Ladeplan
- Ruhemodus bei 10 % Reserve, Aufwecken bei 9 % und vor geplantem Ladebeginn
- Anzeige von Ladezustand, Lade-/Entladeleistung, DC-Leistung, Sollwert und Regelungsstatus
- Überwachung von Verbindung, Schreibbestätigung und konkurrierender Steuerung

Entladen erfolgt über den Eigenverbrauchsbetrieb des Wechselrichters. Die Reserve- und Rampenparameter sind fest vorgegeben.

## Installation

### HACS

1. Dieses Repository in HACS als benutzerdefiniertes Repository der Kategorie **Integration** hinzufügen.
2. **Growatt VPP (SPA)** herunterladen und Home Assistant neu starten.
3. Unter **Einstellungen → Geräte & Dienste → Integration hinzufügen** nach **Growatt VPP (SPA)** suchen.

### Manuell

Den Ordner `custom_components/growatt_vpp` nach `/config/custom_components/growatt_vpp` kopieren und Home Assistant neu starten.

## Einrichtung

Im Einrichtungsdialog **Neuinstallation** oder **Bestehende Skriptregelung übernehmen** wählen. Anschließend Modbus-Host, Port, Geräteadresse, EVCC-Status-URL mit `/api/state` und den Batterienamen aus EVCC eintragen.

Über die Optionen lassen sich Ladegrenzen und zusätzliche Netz-/PV-Leistungssensoren auswählen. Ohne zusätzliche Sensoren stammen Netz- und PV-Leistung aus EVCC. Unterstützt werden W und kW; die Netzleistung muss bei Bezug positiv und bei Einspeisung negativ sein.

Die Integration startet ohne Schreibfreigabe. Bei einer **Neuinstallation** können direkt die Betriebsart gewählt und **Regelung freigeben** eingeschaltet werden. Alte Automationen, Helfer und eine Migrationsbestätigung werden dafür nicht benötigt.

Nur beim Ersetzen einer vorhandenen Skriptregelung die [Migrationsanleitung](MIGRATION.md) durchführen. Deren Automation und Freigabehelfer müssen ausgeschaltet sein und im zusätzlichen Übernahmedialog ausgewählt werden.

Bei einer bereits mit Version 0.1.0 angelegten Neuinstallation nach dem Update unter **Konfigurieren → Installationsart → Neuinstallation** wählen und speichern. Die Integration muss dafür nicht gelöscht werden.

Nach einem HA-Neustart, Neuladen oder einer Optionsänderung bleibt die Freigabe aus.

## Betriebshinweise

Es darf nur eine aktive Steuerung auf den Wechselrichter schreiben. Die direkte EVCC-Batteriesteuerung muss ausgeschaltet bleiben; der Optimizer kann weiter Ladepläne erstellen.

Die VPP-Freigabe läuft nach spätestens zwei Minuten ohne Erneuerung ab. Der WR-Ruhemodus besitzt jedoch keinen eigenen Aufweck-Timer: Bei einem vollständigen HA- oder Modbus-Ausfall bleibt das automatische Aufwecken aus.

Leistungsgrenzen von Wechselrichter und BMS gelten weiterhin. Die native Integration ist noch nicht für den produktiven Dauerbetrieb abgenommen.

## Entwicklung

```bash
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests -v
```

Die Tests laufen mit simulierten Modbus- und EVCC-Antworten.

Registerbelegung und technische Details stehen in [PORTIERUNG.md](PORTIERUNG.md).
