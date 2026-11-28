# Le plugin `sensors` : l'entrée des appareils

Il ne fait que porter l'événement `sensors.sensed` : l'attention, qui reçoit tous les signaux, fait le reste.

| | |
|---|---|
| Plugin | `plugins/sensors/` |
| Route | `POST /api/perceptions` (`adapters/web/app.py::perceptions`) : `{"device", "text", "pertinence", "emotion", "sensitivity"}`, sous le jeton des appareils ou une session d'opératrice avec CSRF ; un texte vide ou de plus de 400 caractères : 400 ; trop de signaux : 429 |
| Commande | `mika sensors token` |

## Les règles à ne pas casser

- **Le jeton des appareils** est montré une fois ; seule son empreinte est gardée. Un jeton neuf annule l'ancien.
