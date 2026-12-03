# Übergang von der Skriptlösung zur nativen Integration

Diese Anleitung gilt nur beim Ersetzen einer vorhandenen Skriptregelung. Bei einer Neuinstallation im Einrichtungsdialog **Neuinstallation** wählen; es werden keine alten Automationen oder Helfer benötigt. Bereits mit Version 0.1.0 angelegte Neuinstallationen können nach dem Update über **Konfigurieren → Installationsart** umgestellt werden.

Die folgenden Schritte sind eine Anleitung. Der Port führt sie weder bei Installation noch beim ersten Start automatisch aus. Die native Integration wurde bisher nicht produktiv aktiviert.

## Ausgangsstand und Sicherung

Im damaligen Aufbau installiert:

- `/config/growatt_vpp_runtime.py`, Stand 2026-11-28.4.
- `/config/packages/growatt_vpp.yaml`: Helfer, `shell_command.growatt_vpp_schritt` und ereignisbasierte Template-Sensoren.
- Über das HA-UI verwaltete Automation mit historischer ID `1795499502775`, Zehn-Sekunden-Takt, HA-Start und Helferänderungen als Auslöser. Den heutigen Entitätsnamen in HA prüfen, nicht aus dieser ID raten.
- `input_boolean.growatt_vpp_freigabe`, `input_select.growatt_vpp_betriebsart`, `input_number.growatt_vpp_ladeziel`.
- UI-Skript `script.growatt_nachtruhe_aktivieren`, später als Aktivierungsbutton für die EVCC-Speicherautomatik beschriftet.
- `/config/growatt_vpp_state.json`, zugehöriger Lock und Ereignisprotokoll.

Vor einer Übernahme ein aktuelles HA-Backup und Kopien der obigen Dateien einschließlich `automations.yaml` und `scripts.yaml` erstellen. Die direkt gesicherte Laufzeitdatei und die damaligen Installations-/Testprotokolle sind separat lokal archiviert. Das ersetzt keine aktuelle Sicherung der live verwalteten Automation, Skripte und Zustandsdatei. Diese wurden im aktuellen Portierungslauf noch nicht erneut vollständig aus HA exportiert.

## Erst beobachten

1. Native Integration installieren und ohne Schreibfreigabe einrichten. EVCC und alte Regelung unverändert lassen.
2. Messwerte und Vorzeichen vergleichen. Die neue Integration verwendet separate Entitätskennungen, damit alte Dashboard- und Template-Sensoren nicht überschrieben werden.
3. Nur das dokumentierte SPA-/Firmwareprofil verwenden. Authentifizierte EVCC-Endpunkte mit URL-Passwörtern werden nicht unterstützt.

## Kontrollierte Übernahme — als gesonderter Arbeitsschritt

1. Alte Growatt-Freigabe im HA-UI ausschalten, **während die alte Automation noch läuft**. Abwarten, bis diese den eigenen Ruhemodus beendet und VPP-Steuerung zurückgegeben hat.
2. Prüfen, dass `growatt_vpp_state.json` weder `owned=true` noch `night_sleep_owned=true` enthält. Bei Fehlern nicht weitergehen; keine Besitzdaten von Hand löschen.
3. Alte Regelungsautomation im HA-UI ausschalten. Laufenden Aufruf vollständig auslaufen lassen; mindestens 50 Sekunden warten und prüfen, dass kein Skriptaufruf mehr läuft. Alte Aktivierungsbuttons/Skripte bis zum Rückbau nicht verwenden.
4. EVCC darf weiter optimieren, aber nicht direkt die Batterie steuern: `optimizerAutomatic` passiv, keine aktive Netzlade-/Entladesteuerung und keine externe Batteriemodusvorgabe. Die Integration prüft die verfügbaren API-Felder bei jedem Regelungsschritt.
5. In den Optionen der neuen Integration die **tatsächliche alte Automation und den alten Freigabehelfer** auswählen; beide müssen existieren und `off` sein. „Migration abgeschlossen“ erst nach den vorigen Schritten bestätigen. Der native Freigabeschalter bleibt weiterhin aus.
6. Hardware-/Firmwarekennung und Messwerte vergleichen. Das Aktivieren der nativen Freigabe prüft die Kennungen erneut. Zunächst Eigenverbrauch wählen; weitere Modi und begrenzte Hardwaretests separat planen und ausdrücklich freigeben. Dieses Repository führt keine Inbetriebnahmetests automatisch aus.

Alte Helfer und Automation vorerst behalten und ausgeschaltet lassen: Die neue Integration kontrolliert deren Zustände als Sperre. Entfernte oder unbekannte Zustände gelten nicht als sichere Freigabe. Sie dürfen während des nativen Betriebs nicht erneut aktiviert werden. Andere Modbus-Schreiber müssen ebenfalls ausgeschaltet bleiben.

## Neustart und Fehler

- Native Freigabe startet aus. Eigene alte VPP-/Schlafbesitzdaten werden getrennt gespeichert und bei erfüllten Sperren zuerst zurückgenommen.
- Recoverable Plan-/Lesefehler behalten den vorhandenen Wiederholmechanismus. Echte Fremdsteuerung und Gerätewarnungen verriegeln weiter.
- Ungültige gewählte HA-Leistungssensoren beenden native Kontrolle und lösen eine eigene Freigaberücknahme aus, sofern kein fremder Schreiber aktiv ist.
- Kommunikationsausfall kann die Rücknahme verhindern. Bei WR-Ruhemodus reicht der VPP-Leaseablauf nicht zum Aufwecken; dafür ist wieder funktionierendes HA/Modbus oder eine geeignete manuelle Bedienung nötig.

## Rückkehr zur alten Regelung

1. Native Freigabe ausschalten. Rücklesen, dass eigener VPP- und Schlafbesitz beendet sind. Bei fehlgeschlagener Rücknahme keine alte Regelung parallel einschalten.
2. Native Integration deaktivieren bzw. entladen. Die alte Automation bleibt bis zum bestätigten Ende dieses Schritts aus.
3. Alte Dateien und Helfer prüfen. Erst dann alte Automation und bei Bedarf deren Freigabe manuell wieder aktivieren.

Die Zustandsdateien sind getrennt. Niemals native Besitzdaten in die alte Zustandsdatei kopieren oder umgekehrt. Der gemeinsame Lock wird absichtlich beibehalten.
