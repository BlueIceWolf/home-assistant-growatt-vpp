# Growatt VPP für Home Assistant

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="custom_components/growatt_vpp/brand/dark_logo@2x.png">
  <img src="custom_components/growatt_vpp/brand/logo@2x.png" alt="Growatt VPP" width="420">
</picture>

Lokale Batteriesteuerung für Growatt-Wechselrichter über Modbus und den EVCC-Optimizer. EVCC erstellt den Ladeplan; die Integration steuert Ladeleistung, Energiereservierung und Eigenverbrauch.

**Status:** Experimentelle Version 0.1.8.

## Voraussetzungen

- Home Assistant ab 2026.12
- Growatt mit erreichbaren VPP-Registern; Funktionsumfang gemäß Geräteprofil
- Modbus-TCP-Verbindung, beispielsweise über ein TCP/RTU-Gateway
- EVCC mit aktiviertem Optimizer und erreichbarer Status-API

## Gerätefamilien

Die Familie wird über die ausgelesene DTC-Kennung erkannt. Firmware und BDC-Nennleistung werden zusätzlich geprüft. Gleiche Familie bedeutet keine automatische Freigabe sämtlicher Modelle und Firmwarestände.

| Familie | DTC | Verfügbare Funktionen |
| --- | --- | --- |
| SPA 4000–10000TL3 BH-UP | 3725 | Geprüftes 10-kW-Profil: bisherige Regelung einschließlich Ruhemodus |
| SPH 4000–10000TL3 BH-UP | 3601 | Geprüftes 10-kW-Profil: Beobachtung, Eigenverbrauch, Laden bis 500 W und Ruhemodus; separate VPP-Entladesperre noch gesperrt |
| SPH 3000–6000TL BL | 3502 | Erkennung und lesende VPP-Diagnose |
| SPA 3000–6000TL BL | 3735 | Erkennung und lesende VPP-Diagnose |
| MIN 2500–6000TL-XH/XH(P) | 5100 | Erkennung und lesende VPP-Diagnose |
| MIC/MIN 2500–6000TL-X/X2 | 5200 | Erkennung und lesende VPP-Diagnose |
| MIN 7000–10000TL-X/X2 | 5201 | Erkennung und lesende VPP-Diagnose |
| MOD-XH/MID-XH | 5400 | Erkennung und lesende VPP-Diagnose |
| WIT 100KTL3-H | 5601 | Erkennung und lesende VPP-Diagnose |
| WIS 215KTL3 | 5800 | Erkennung und lesende VPP-Diagnose |

Die beiden freigegebenen 10-kW-Profile verwenden die Firmwarewörter `[22849, 12590, 12288, 23108, 16705, 8]`. Abweichende Firmware, andere Nennleistungen und unbekannte DTC-Kennungen bleiben lesend. Bei nicht verfügbaren VPP-Batterieregistern bleibt die Gerätekennung sichtbar; Messwerte werden nicht aus einer anderen Registerfamilie übernommen.

Die Profilfreigaben für Laden, Entladesperre und Ruhemodus sind getrennt. Beim SPH wurde eine 500-W-Ladeanforderung mit einminütiger Freigabe geprüft. Seit 0.1.6 ist auch der WR-Ruhe-/Wiederanlauf am SPH bestätigt: rund 10 Sekunden Software-Stopp, gemeldete DC-Leistung 0 W, anschließend fehlerfreier Wiederanlauf nach rund 74 Sekunden. Damit ist der Ruhemodus für dieses Profil freigegeben. Aufwecken bei 9 %, Reserve-Nachladung bis 13 % und erneutes Parken werden zusätzlich mit simulierten Zuständen geprüft. Ein vollständiger natürlicher 9→13-%-Zyklus wurde nicht als Hardware-Langzeittest durchgeführt.

## Funktionen

- Grafische Einrichtung von Modbus-Verbindung, EVCC-Anbindung und Sensoren
- Automatische EVCC-Erkennung und Batterieauswahl
- Eigenverbrauch, EVCC-Empfehlung, Entladesperre und manuelles Laden
- Einstellbare Ladeobergrenze und oberer SoC für Netzladen
- PV-Vorrang und Energiereservierung nach EVCC-Ladeplan
- Bei freigegebenem Ruheprofil: Ruhemodus bei 10 % Reserve, Aufwecken bei 9 % und vor geplantem Ladebeginn
- Anzeige von Ladezustand, Lade-/Entladeleistung, DC-Leistung, Sollwert und Regelungsstatus
- Überwachung von Verbindung, Schreibbestätigung und konkurrierender Steuerung

Entladen erfolgt über den Eigenverbrauchsbetrieb des Wechselrichters. Die Reserve- und Rampenparameter sind fest vorgegeben. Die Ladeanforderung wird zusätzlich auf die Obergrenze des geprüften Profils begrenzt; diese steht in den Attributen des Statussensors. Beim SPH gibt die Integration nach Erreichen der oberen Ladegrenze oder bei Ladeziel 0 W ihre VPP-Ladefreigabe zurück. Sie wechselt dabei nicht in die noch ungeprüfte VPP-Entladesperre.

## Installation

### Marketplace

1. Unter **Einstellungen → Marketplace → Über Link hinzufügen** dieses Repository eintragen: `https://github.com/BlueIceWolf/home-assistant-growatt-vpp`.
2. Als Typ **Integration** wählen und **Growatt VPP** installieren.
3. Unter **Einstellungen → Geräte & Dienste → Integration hinzufügen** nach **Growatt VPP** suchen.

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

Betriebsart, Ladeziel und Freigabe werden pro Einrichtung gespeichert. Nach einem Neustart oder Neuladen prüft die Integration zunächst Konfiguration, Sperren, konfigurierte Sensoren und Geräteprofil. Bei vorübergehenden Lesefehlern wartet sie und prüft erneut. Der Schalter zeigt dabei die angeforderte Freigabe. Die Statusattribute `resume_pending` und `enabled` zeigen Wartezustand und tatsächliche Freigabe. Ausschalten bricht den Wiederanlauf ab. Nach geänderter Konfiguration oder abweichendem Geräteprofil ist eine neue Freigabe erforderlich. Beim ersten Update ohne gespeicherte Einstellungen einmal EVCC-Empfehlung wählen und die Regelung bewusst freigeben.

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
