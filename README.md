# RegelRecordings

Gesprekken opnemen, transcriberen en samenvatten op je eigen Mac, met labels om ze terug te vinden.

- **Opnemen** in de browser, of een bestaand audiobestand of transcript importeren.
- **Transcriberen** lokaal met whisper.cpp. Kies het model per opname: large-v3-turbo (snel) of large-v3 (nauwkeuriger).
- **Samenvatten** met Claude (via je abonnement in Claude Code), GPT of lokaal met een model in Ollama. Kies het model per opname.
- **Labels** per opname, filteren op label, en zoeken in titels, labels en tekst.
- Transcript en samenvatting zijn te bewerken, te openen in je teksteditor en te downloaden (txt, srt). Je kunt ook een bestaand transcript of een bestaande samenvatting aan een opname koppelen.
- De prompt voor de samenvatting is zichtbaar en per keer aan te passen; bij elke samenvatting wordt bewaard welke prompt is gebruikt.

## Starten

```bash
./start.sh
```

De eerste keer installeert het script whisper.cpp en ffmpeg (via Homebrew). De app zelf gebruikt alleen Python 3.10+ uit de standaardbibliotheek. Daarna gaat de browser open op http://localhost:8765.

De eerste keer loop je door een paar stappen om alles te koppelen. Elke stap kun je overslaan; je vindt ze later terug bij Instellingen.

1. **Transcriberen**: download een whisper-model (begin met Large v3 turbo).
2. **Lokale modellen**: installeer Ollama (ollama.com) en kies een model uit de lijst. De app laat zien welke modellen in het geheugen van je Mac passen (bij 16 GB is Gemma 4 12B de aanrader). Dan verlaat er niets je Mac.
3. **Claude**: loopt via Claude Code, met je Claude-abonnement (Pro of Max). Geen API-sleutel en geen betalen per token: samenvattingen tellen mee in de gebruikslimieten van je abonnement. Heb je Claude Code nog niet, installeer het (`curl -fsSL https://claude.ai/install.sh | bash`) en klik op **Inloggen met Claude**.
4. **GPT**: OpenAI kent geen inloggen voor eigen apps, dus je koppelt met een API-sleutel van platform.openai.com. De sleutel gaat in je macOS-sleutelhanger, niet in een bestand.

Tip: vul bij Instellingen een **woordenlijst** in met namen en vaktermen. Whisper spelt die dan goed, en maakt minder losse brokjes tekst.

## Waar staat wat

| Wat | Waar |
|---|---|
| Opnames (één map per opname: audio, transcript, samenvatting, meta.json) | `~/Opnames` |
| Verwijderde opnames | `~/Opnames/.prullenbak` |
| Whisper-modellen | `~/.whisper-models` |
| Instellingen | `~/.config/regelrecordings` |
| Claude-login | die van Claude Code (`claude auth status`) |
| GPT-sleutel | macOS-sleutelhanger, onder "RegelRecordings OpenAI" |

Andere plekken of poort: zet `OPNAME_DATA`, `WHISPER_MODELS` of `OPNAME_PORT` voordat je `./start.sh` draait.

## Goed om te weten

- **Privacy.** De audio en het transcriberen blijven op je Mac. Bij samenvatten met Claude of GPT gaat het transcript naar Anthropic of OpenAI; met Ollama blijft alles lokaal.
- **Je bestanden gaan nooit mee in git.** Opnames staan buiten de repo, in `~/Opnames`, en `.gitignore` sluit audio, transcripten, samenvattingen en instellingen ook binnen de repo uit.
- **Online vergaderingen.** De tool neemt de microfoon op. Het geluid van anderen komt alleen mee als het uit de speakers klinkt; met een koptelefoon hoor je ze niet terug in de opname.
- **Laat het tabblad open** tot je op Gereed drukt. De opname zit tot dan in de browser.
- **Woordenlijst en `-mc 0` gaan niet samen.** `-mc 0` (herhalingen tegengaan) schakelt de woordenlijst uit. Daarom gebruikt de tool `-mc 0` alleen als de woordenlijst leeg is.
- Wie er spreekt herkent de tool niet.
- De server luistert alleen op localhost.
