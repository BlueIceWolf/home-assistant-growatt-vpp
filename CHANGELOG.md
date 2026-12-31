# Änderungen

## 0.1.8

- Betriebsart, Ladeziel und Freigabe bleiben nach einem Neustart gespeichert.
- Vor dem Wiederanlauf prüft die Integration Konfiguration, Geräteprofil, Sensoren und Sperren.
- Die Statusattribute `requested_mode`, `resume_pending` und `enabled` zeigen die gewünschte Betriebsart und den Stand der Freigabe.
- Beim ersten Update ohne gespeicherte Einstellungen die Betriebsart einmal wählen und die Regelung ausdrücklich freigeben.

## 0.1.7

- SPH gibt bei oberer Ladegrenze oder Ladeziel 0 W die eigene VPP-Steuerung zurück.
- Kein indirekter Wechsel von Laden in eine noch ungeprüfte VPP-Entladesperre.
- Regressionstests für laufende Ladung, Ladebeginn am oberen SoC und Ladeziel 0 W.

## 0.1.6

- Ruhemodus für das geprüfte SPH-TL3-BH-UP-Profil freigegeben.
- Software-Stopp und fehlerfreier Wiederanlauf am 10-kW-SPH bestätigt.
- SPH-Regressionstests für Aufwecken bei 9 %, Reserve-Nachladung bis 13 % und erneutes Parken.
- Separate VPP-Entladesperre und Ladegrenze bleiben unverändert.

## 0.1.5

- Automatische Familien-, Firmware- und BDC-Erkennung mit tatsächlicher Geräteanzeige.
- Getrennte Freigaben für Laden, Entladesperre und Ruhemodus je Geräteprofil.
- SPH-TL3-BH-UP-Profil für geprüftes Laden bis 500 W und Eigenverbrauch ergänzt.
- Weitere dokumentierte DTC-Familien mit lesender VPP-Diagnose.
- Aussagekräftige Profilabweichungen und bereinigte Hardwaredaten in der Diagnose.

## 0.1.4

- Hilfe zur EVCC-Adresse in README und Einrichtungsdialog ergänzt.
- Standardport, Status-API und Unterschied zum HA-Seitenleisten-Link erklärt.

## 0.1.3

- Eigenes Integrationssymbol und Logo für Home Assistant und Marketplace.
- Helle, dunkle und hochauflösende Bildvarianten.
- Kategorie Energie / Solar und Batterien im Integrationsmanifest.
- Passende Symbole für Betriebsart, Ladeziel, Freigabe und Ruhemodus.
- Installationsanleitung für den integrierten Home-Assistant-Marketplace.

## 0.1.2

- Automatische Erkennung von EVCC-Instanzen über mDNS bei der Einrichtung.
- Batterien werden aus EVCC gelesen; bei mehreren Speichern erscheint eine Auswahl.
- Manuelle Adresseingabe bleibt verfügbar, auch ohne Netzwerkerkennung.
- EVCC-Erkennung und Batterieauswahl sind auch über die Optionen erreichbar.
- Verbindung und Batteriekennungen werden vor dem Speichern geprüft.

## 0.1.1

- Auswahl zwischen Neuinstallation und Übernahme einer bestehenden Skriptregelung.
- Neuinstallation ohne alte Automationen, Helfer oder Migrationsbestätigung möglich.
- Übernahmedialog erscheint nur beim Ersetzen einer bestehenden Regelung.
- Installationsart bestehender Einträge kann über die Optionen geändert werden.
- Vorhandene alte Skriptregelung und Besitzdaten bleiben Sperrgründe für eine Neuinstallation.

## 0.1.0

- Erste native Integration mit Modbus, EVCC, Gerätesensoren und Batteriesteuerung.
