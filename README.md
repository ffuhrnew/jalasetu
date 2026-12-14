# Jālasetu · जालसेतु

*A bridge between Reticulum/LXMF, Meshtastic and MeshCore, as an installable building kit. Early stage, nothing to install yet.*

**Jālasetu** heißt „Netzbrücke“ (*jāla* = Netz, *setu* = Brücke). Das Projekt verbindet Reticulum/LXMF, Meshtastic und MeshCore und soll sich als Baukasten auf einem frischen Rechner ohne Handarbeit installieren und über eine Web-Oberfläche verwalten lassen.

> **Stand:** Gerüst. Hier liegt noch kein lauffähiger Code.

## Aufbau

```
                 rnsd  (besitzt die Shared Instance)
                  |
     +------------+-------------+
     |                          |
 jalasetu-Bridge         weitere Programme
 LXMF <-> Meshtastic     (NomadNet, rnsh, samvada ...)
      <-> MeshCore
```

- **Ein `rnsd` pro Rechner.** Alle anderen Programme hängen sich als Clients daran.
- **Eigene Identität.** Die Bridge hat ihre eigene LXMF-Adresse.
- **Neben samvada, nicht darin.** [samvada](https://github.com/ffuhrnew/samvada) kann auf demselben Rechner laufen, wird aber nicht vorausgesetzt.

Die Schritte stehen in [PLAN.md](PLAN.md).

## Dank und Lizenzen

Jālasetu baut auf [Reticulum](https://github.com/markqvist/Reticulum) und [LXMF](https://github.com/markqvist/LXMF) von Mark Qvist auf. Beide stehen unter der Reticulum License mit eigenen Nutzungsbedingungen. Die Python-Bibliotheken von [Meshtastic](https://github.com/meshtastic/python) (GPL-3.0) und [MeshCore](https://github.com/meshcore-dev/meshcore_py) (MIT) werden bei der Installation bezogen und nicht mitgeliefert.

Jālasetu selbst steht unter der [GPL-3.0](LICENSE).
