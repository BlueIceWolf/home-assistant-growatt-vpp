# Growatt VPP für Home Assistant

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="custom_components/growatt_vpp/brand/dark_logo@2x.png">
  <img src="custom_components/growatt_vpp/brand/logo@2x.png" alt="Growatt VPP" width="420">
</picture>

Lokale Batteriesteuerung für den Growatt SPA über Modbus und den EVCC-Optimizer. EVCC erstellt den Ladeplan; die Integration steuert Ladeleistung, Energiereservierung und Eigenverbrauch.

**Status:** Experimentelle Version 0.1.4.

## Voraussetzungen

- Home Assistant ab 2026.12
- Growatt SPA 10000TL3 BH-UP mit DTC 3725 und Firmware YA1.0 / YBAB030308 / ZDAA-0008
- Modbus-TCP-Verbindung, beispielsweise über ein TCP/RTU-Gateway
- EVCC mit aktiviertem Optimizer und erreichbarer Status-API

Andere Geräte- und Firmwareprofile werden derzeit nicht unterstützt.

## Funktionen

- Grafische Einrichtung von Modbus-Verbindung, EVCC-Anbindung und Sensoren
- Automatische EVCC-Erkennung und Batterieauswahl
- Eigenverbrauch, EVCC-Empfehlung, Entladesperre und manuelles Laden
- Einstellbare Ladeobergrenze und oberer SoC für Netzladen
- PV-Vorrang und Energiereservierung nach EVCC-Ladeplan
- Ruhemodus bei 10 % Reserve, Aufwecken bei 9 % und vor geplantem Ladebeginn
- Anzeige von Ladezustand, Lade-/Entladeleistung, DC-Leistung, Sollwert und Regelungsstatus
- Überwachung von Verbindung, Schreibbestätigung und konkurrierender Steuerung

Entladen erfolgt über den Eigenverbrauchsbetrieb des Wechselrichters. Die Reserve- und Rampenparameter sind fest vorgegeben.

## Installation

### Marketplace

1. Unter **Einstellungen → Marketplace → Über Link hinzufügen** dieses Repository eintragen: `https://github.com/BlueIceWolf/home-assistant-growatt-vpp`.
2. Als Typ **Integration** wählen und **Growatt VPP (SPA)** installieren.
3. Unter **Einstellungen → Geräte & Dienste → Integration hinzufügen** nach **Growatt VPP (SPA)** suchen.

Das Integrationssymbol wird mitinstalliert und in den Geräte-, Integrations- und Marketplace-Ansichten verwendet. Bei einem Update Home Assistant neu starten; falls noch ein altes Platzhalterbild erscheint, die Browseransicht neu laden.

### Manuell

Den Ordner `custom_components/growatt_vpp` nach `/config/custom_components/growatt_vpp` kopieren und Home Assistant neu starten.

## Einrichtung

Im Einrichtungsdialog **Neuinstallation** oder **Bestehende Skriptregelung übernehmen** wählen. Anschließend Modbus-Host, Port und Geräteadresse eintragen.

Das Feld **EVCC-Adresse** für die automatische Suche leer lassen. EVCC wird über seine mDNS-Ankündigung im lokalen Netzwerk gesucht und über die Status-API geprüft. Eine eindeutig gefundene Instanz mit einer Batterie wird automatisch übernommen. Bei mehreren Instanzen oder Batterien erscheint eine Auswahl.

Falls die Netzwerkerkennung nicht verfügbar ist, etwa zwischen getrennten VLANs, kann die EVCC-Adresse manuell eingegeben werden. Basisadresse oder vollständige URL mit `/api/state` werden unterstützt. Eine Anmeldung an der EVCC-API wird derzeit nicht unterstützt.

Läuft EVCC als App/Add-on auf demselben Rechner wie Home Assistant, verwendest du normalerweise:

- **Basisadresse:** `http://HA-HOST:7070`
- **Status-API:** `http://HA-HOST:7070/api/state`

`HA-HOST` durch die lokale IP-Adresse oder den Hostnamen deines HA-Rechners ersetzen. Den HA-Port `8123` dabei nicht übernehmen. Unter **Einstellungen → Apps/Add-ons → EVCC → Konfiguration → Netzwerk** prüfen, welcher Port für die EVCC-Weboberfläche freigegeben ist; bei einem abweichenden Port diesen statt `7070` verwenden. Die [EVCC-Dokumentation](https://docs.evcc.io/en/installation/home-assistant/) beschreibt den Standardzugriff.

Der HA-Seitenleisten-Link mit `/ingress` oder `/api/hassio_ingress/` ist keine direkte EVCC-API-Adresse. Zum Prüfen die Status-API im Browser öffnen: Sie sollte EVCC-Daten als JSON anzeigen.

Über die Optionen lassen sich Ladegrenzen und zusätzliche Netz-/PV-Leistungssensoren auswählen. Ohne zusätzliche Sensoren stammen Netz- und PV-Leistung aus EVCC. Unterstützt werden W und kW; die Netzleistung muss bei Bezug positiv und bei Einspeisung negativ sein.

Die Integration startet ohne Schreibfreigabe. Bei einer **Neuinstallation** können direkt die Betriebsart gewählt und **Regelung freigeben** eingeschaltet werden. Alte Automationen, Helfer und eine Migrationsbestätigung werden dafür nicht benötigt.

Nur beim Ersetzen einer vorhandenen Skriptregelung die [Migrationsanleitung](MIGRATION.md) durchführen. Deren Automation und Freigabehelfer müssen ausgeschaltet sein und im zusätzlichen Übernahmedialog ausgewählt werden.

Bei einer bereits mit Version 0.1.0 angelegten Neuinstallation nach dem Update unter **Konfigurieren → Installationsart → Neuinstallation** wählen und speichern. Die Integration muss dafür nicht gelöscht werden.

Zur erneuten EVCC-Suche bei einer bestehenden Einrichtung unter **Konfigurieren** die EVCC-Adresse leeren und fortfahren. Modbus-Adresse und bestehende Regelungsparameter werden dadurch nicht automatisch geändert.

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
