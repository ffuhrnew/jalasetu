# Plan

## 1. Installer

- Installation auf einem frischen Debian bzw. Raspberry Pi OS ohne Handarbeit
- eigener Systembenutzer, Programm unter `/opt`, Einstellungen unter `/etc`
- vorhandenen `rnsd` mitbenutzen statt einen zweiten aufzusetzen
- dessen Transport-Identity nie verändern (andere Clients hängen daran)
- Start erst, wenn die Shared Instance offen ist
- wiederholbar, mit Prüfschritt vorab und Rückweg
- `taranda`-Altinstallationen: vorhandene Identitäten übernehmen

## 2. Bridge

- LXMF, Meshtastic und MeshCore
- Code schrittweise übernehmen, frei von persönlichen Werten
- Beispielkonfiguration statt echter Einstellungen

## 3. Web-Oberfläche

- Status der Dienste, Funkgeräte und Verbindungen
- Einstellungen ändern, ohne Dateien von Hand zu bearbeiten
- Anmeldung, bevor etwas geändert werden kann

## Offen

- Name des Systembenutzers und der Verzeichnisse
- unterstützte Funk-Hardware
- Verhältnis zu Docker und virtuellen Maschinen

## Was nie ins Repository gehört

Identity-Dateien, Schlüssel, Passwörter, Kanalschlüssel, echte Adressen, Hashes und Allowlisten.
