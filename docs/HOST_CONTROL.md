# Host-gesteuerter Betrieb

`--host-controlled` verhindert autonome Titelwahl. PartyQueue bleibt autoritativ.

| Methode | Endpunkt | Funktion |
| --- | --- | --- |
| POST | `/api/queue` | Video zur Vorbereitung einreichen (`url`) |
| PUT | `/api/queue/order` | Alle ausstehenden IDs in gewünschter Reihenfolge (`ids`) |
| POST | `/api/play` | Bekannte Video-ID zur Wiedergabe anfordern (`id`) |
| POST | `/api/skip` | Aktuelle/angeforderte ID überspringen (`id`) |
| POST | `/api/flush` | Wiedergabe, Vorbereitung und Session-Cache vollständig beenden |
| GET | `/api/status` | Status, `current`, `requested`, `selected`, Cache und Items |
| GET | `/api/health` | Dienstversion und Betriebsstatus |

Schreiboperationen benötigen `X-API-Key`; Cookies-Endpunkte ebenfalls. `GET /api/status` und `/live.m3u8` sind im LAN lesbar. Ein neuer Party-Start wartet auf den bestätigten Flush. Bei 503 keinen Partywechsel erzwingen.
