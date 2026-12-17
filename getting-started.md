<p align="center"><a href="README.md">← Mika</a>　·　<a href="demarrer.md">Français</a>　/　<b>English</b></p>

<p align="center"><img src=".github/readme/mika-joyeuse.webp" width="116" alt="Mika smiling"></p>

# Getting started with Mika

**Already have an account?** Open the link from the person hosting Mika. Sign in and select **Chat**.

**Want to host Mika yourself?** Start with [the Linux setup](#install-mika-on-linux).
The `localhost` links in this guide work on the computer running Mika.

Mika, her web and Android apps and the Teams extension speak English or French. The admin console and the detailed setup
guides are in French. This page uses the labels you’ll see on screen.

## Try a conversation

Tell Mika about something you’ve been wanting to do. You can try this without connecting any other services.

> I’d love to see my first meteor shower. What would you pack for a night outdoors?

Now give her a constraint.

> We’re cycling there. Could you make a packing list for a single backpack and send it as a text file?

You can open the file right in the chat. If you already have an account, you can also [pick up the conversation on Android](#take-mika-with-you-on-android).

## Install Mika on Linux

You’ll need **Git**, **Python 3.12 or later** with `venv`, **Node.js 24** (or 22 starting with 22.12) and **npm**.
Mika needs a language model to reply. You can run one locally with Ollama or use an API key from a provider such as Anthropic.

### 1. Start Mika

Open a terminal to download the project and start the server. If you already have the project, open its folder and start at `cd backend`.

```bash
git clone https://github.com/ad1rie1/Mika-IA-Companion.git
cd Mika-IA-Companion
cd backend
python3 -m venv .venv
.venv/bin/pip install -e ".[llm,memory]"
echo "MIKA_LANGUAGE=en" >> .env
.venv/bin/python -m mika serve
```

Leave this terminal open. Mika stores your data in `backend/data/v2`.

`MIKA_LANGUAGE=en` makes Mika think, talk and show her apps in English. Without it, everything is in French. Set it before
your first conversation. If you change it later, restart the server. Earlier messages and memories keep their language.

### 2. Create your account and choose a model

1. Open [the console](http://localhost:8001/admin/). The first account you create can manage Mika’s settings.
2. Go to **Réglages › Modèles de texte › Fournisseurs › Ajouter**. Name your provider and select its type.
3. For Ollama, start it and run `ollama list` to check that a model is available. For an online service, enter your API key. For Claude Code or Codex, follow the [sign-in instructions](backend/README.md#connexion-de-codex-ou-de-claude-code).
4. Click **Charger la liste**, select a model and save. Mika uses this first provider to reply to you.

### 3. Open the chat

Open a **second terminal** in the `Mika-IA-Companion` folder. Keep both terminals open.

```bash
cd frontend/Web
npm ci
npm run dev
```

Open [the chat](http://localhost:4173), sign in with the same account and [send Mika a message](#try-a-conversation).
If she doesn’t reply, check [the server status](http://localhost:8001/health).
Under **Réglages › Modèles de texte › Qui sert quoi**, check that **répondre** has a model assigned to it.

Next time, run just the last command in each terminal from its respective folder.

## Take Mika with you on Android

For Android 10 or later, follow the [build and installation guide](frontend/Android/README.md#construire).
In the app, enter the server address and sign in with your web account.
To try it with your phone connected over USB, see [connection options](frontend/Android/README.md#se-connecter-au-serveur).

You can chat whenever the app is open. To get messages while the app is closed, [set up notifications](#connect-your-services).

## Give Mika a new look

Open **Réglages › Personnage › Apparence** in the console. Try a new hairstyle or outfit and see it in motion
with one of the 21 animations. Choose **Comparer** to compare it with her current look.
**Appliquer au chat** updates her avatar for everyone on the web and Android.

---

## For the person hosting Mika

To connect from other devices, follow the [deployment guide](backend/deploy/README.md) and
[set up HTTPS](backend/deploy/docs/mandataire.md). Keep keys and credentials on the server and out of the repository.

The [advanced setup guide](backend/README.md#1-installer) covers the optional `ssh` package for the bastion
and `keepass` for importing a copy of a KeePass vault. To connect Mika to Teams on the web, follow the
[Chrome extension guide](frontend/ExtensionChromeTeams/README.md).

The [3D editor](frontend/Web/docs/apparence.md) uses the bundled model. You can regenerate its
[21 animations](frontend/Assets/animations/README.md) locally without a Mixamo account.
With no active profile, you can try your own model locally at `frontend/Assets/models/default.vrm`.
Git ignores this file, but browsers can download it if your server makes it available.

### Connect your services

Each service is optional. The guides also explain how to test each connection.

| To… | What you’ll need |
|---|---|
| [Receive Android notifications](backend/deploy/docs/telephone.md) | One Firebase app per Android build variant and a service account on the server. |
| [Sync Google Calendar](backend/deploy/docs/google.md) | A desktop OAuth client for local testing or a web client for direct sign-in over HTTPS. Mika supports one client per server. Check the [terms for AI use](backend/deploy/docs/google.md#3-créer-les-identifiants-oauth). |
| [Connect Outlook, Hotmail or Microsoft 365](backend/deploy/docs/microsoft.md) | The built-in client for personal accounts or your own Microsoft Entra application ID. For a work calendar, [configure the tenant through Mika’s API first](backend/deploy/docs/microsoft.md#agendas). The setup wizard uses the personal account directory. |

### Set up the map

Open **Réglages › Tous les réglages › Carte et téléphone** and start with the base map. Both API keys are optional.

| To… | Where to go |
|---|---|
| [Load OpenStreetMap](backend/deploy/docs/cartes.md) | Select the base map in **Carte de sa position**. Set up search in **Lieux et adresses** and routes in **Itinéraires**. You can try a small area around Nantes first. |
| [Find places to visit and upcoming events](backend/deploy/docs/cartes-tourisme-avis.md#datatourisme) | Paste the key into **Données touristiques (DATAtourisme)** or set `MIKA_DATATOURISME_API_KEY` on your server. |
| [Show Google ratings, opening hours and reviews](backend/deploy/docs/cartes-tourisme-avis.md#google-places) | If your agreement allows it, paste your Places API (New) key into **Avis (Google)** or set `MIKA_GOOGLE_PLACES_API_KEY` on your server. |

**For a new installation billed in the European Economic Area, leave Google Places off.**
Mika shows reviews alongside the map and caches them. [Google’s terms, section 15](https://cloud.google.com/terms/maps-platform/eea/maps-service-terms)
restrict these uses. OpenStreetMap and DATAtourisme work without a Google key.

Developers can explore the [engine](backend/ARCHITECTURE.md), [web](frontend/Web/README.md) and [Android](frontend/Android/README.md) documentation in French.

[← Back to Mika](README.md)
