# PitchLab (built on Pitch Perfect)

PitchLab extends Pitch Perfect with a deterministic investor-rehearsal workflow:
Gemini records the transcript and candidate claims, while backend code validates
each quoted excerpt and numeric claim, determines which required pitch topics are
missing, and selects one investor-style question from the first missing topic.
The existing free-form pitch chat remains available separately.

## Starting point and recorded demo

The upstream base is
[Navya-Mittal/Pitch_Perfect-Multimodal_AI_Pitch_Coach](https://github.com/Navya-Mittal/Pitch_Perfect-Multimodal_AI_Pitch_Coach)
at commit `3d08be5b849b8c8fe230c8ebdae87c4d61bd0e4f` (2026-08-18).
The original MIT license is retained.

Run the app and open `/demo` to replay the frozen structured-response fixture for a pitch
that omits its revenue model. The replay does not call Gemini, demonstrates the
generated question and verified excerpts, and shows fabricated claims being
rejected. The same fixture is used by the backend unit tests:

```bash
cd backend
python -m unittest discover -s tests
```

For a live pitch, configure `GEMINI_API_KEY` as described below and upload a
video. The analysis now stores a transcript and typed candidate claims alongside
the original presentation scorecard.

---

## Pitch Perfect upstream application

I built this because I kept running into the same problem: you can practice a pitch or a presentation as many times as you want, but it's genuinely hard to know how it actually lands. You're too close to your own material to catch what's unclear, and reading it off a page doesn't tell you anything about pacing, tone, or whether your slides are pulling their weight.

Pitch Perfect is an AI coach for that. Upload a short video of yourself pitching — a project, a startup idea, a thesis defense, whatever — and it uses Gemini's multimodal API to score you across five axes: clarity, pacing, technical depth, storytelling, and slide quality. Every piece of feedback is tied to a specific timestamp, so instead of "be more confident," you get "at 0:23 you lost the thread explaining your architecture, here's a tighter way to say it." There's also an "Ask my pitch" chat, where you can ask things like *"what would someone ask me after this?"* and get an answer grounded in what you actually said, not generic advice.

## Why Gemini

The core idea only works if one model can watch the video, listen to the audio, and read the slides together — otherwise you're stitching together separate speech-to-text, vision, and language models and losing context between them every time. Gemini 2.5's native multimodal input handles all of that in a single call, which is the real reason I built this on Google's stack rather than piecing together a GPT + Whisper + OCR pipeline.

## What's actually working right now

I'd rather be upfront about where this stands than oversell it:

- **The full app works end-to-end, locally.** Upload a video → FastAPI backend uploads it to Gemini → Gemini returns a grounded 5-axis scorecard → it's saved to MongoDB → the React frontend renders it → the "Ask my pitch" chat answers questions grounded in the scorecard's own timestamped critiques. I've run this full loop myself, start to finish, on real pitch footage.
- **Not yet deployed to the public internet** — it's currently running on my own machine (`localhost`), not on a live URL. That's the next step.
- **Next up:** deploy to Cloud Run so there's a public link, add persistent public share pages, and keep tuning the prompt against more real pitches.

## Try the AI pipeline yourself (no setup needed)

The fastest way to see this work is the Colab notebook — it doesn't need the rest of the app running:

1. Open `notebook/Pitch_Perfect_Gemini_Prototype.ipynb` in [Google Colab](https://colab.research.google.com)
2. Get a free API key from [Google AI Studio](https://aistudio.google.com/apikey)
3. Upload any short pitch video and run the cells

## Running the full app locally

```bash
# Backend
cd backend
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # add your GEMINI_API_KEY
uvicorn main:app --reload --port 8000

# Frontend (separate terminal)
cd frontend
npm install
npm run dev
```

Visit `localhost:5173`, upload a video, and it'll hit the local backend end-to-end.

It will look something like this: 
<img width="941" height="498" alt="desk1" src="https://github.com/user-attachments/assets/8d7d24ad-d714-4e81-b2b2-b9371713f12f" />
<img width="916" height="501" alt="desk2" src="https://github.com/user-attachments/assets/35c507c3-367a-45d8-82c0-b47dee0b55bb" />
<img width="923" height="478" alt="desk3" src="https://github.com/user-attachments/assets/56d90c2a-b09b-4156-8eff-2f90d5a4702c" />


## Stack

Gemini 2.5 (multimodal) · FastAPI · React + TypeScript + Tailwind · MongoDB · built for Google Cloud Run

## About me

I'm Navya, a Computer Engineering student at Trinity College Dublin. I like building things where the interesting part is a real judgment call — here, that was betting on native multimodal input instead of a stitched pipeline, and designing the scorecard to cite evidence instead of just outputting a number. Happy to walk through any part of the code or the reasoning behind it.
