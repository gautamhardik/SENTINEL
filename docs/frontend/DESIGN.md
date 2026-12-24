# Design of the web app

A payment becomes a glass marble. You build it, it rolls down a coaster above the clouds, and the fraud model decides how the ride ends. The app is one continuous world, not a set of pages.

## What stands for what

| In the world | In the data |
| :--- | :--- |
| Object inside the glass | Payment method: chain (ACH), cheque, card, copper coil (wire), roll of notes, coin (Bitcoin), seedling (reinvestment) |
| Size of the marble | Amount, on a logarithmic scale from 1 to one million |
| Waiting before the top of the first hill | The request to the scoring service is still running |
| A hoop | One of the up to five strongest reasons (SHAP) |
| Hoop colour and arrow | Red and up: raised the risk. Green and down: lowered it |
| Rolling back to the start | The request failed |
| Flag, drone, cage, cage with cracked marble | Approve, approve with monitoring, hold, decline |

Nothing in the ride is invented: hoops, colours and endings come from the response of the API.

## Look

- **Type:** Bagel Fat One for headlines and buttons, Instrument Sans for everything else.
- **Interface colours:** ink `#0b1a52`, cream `#fff4df`, tangerine `#ff5a1f`, lemon `#ffc62b`. Solid shapes, no glass panels.
- **Mood:** one set of colours describes sky, light and shadow ([`moods.ts`](../../frontend/src/world/moods.ts)). It changes from day to golden hour to night during the ride, and to one of four endings. All materials read the same values.

## Code

| File in `frontend/src/world/` | Task |
| :--- | :--- |
| `world.ts` | Stages, ride physics, camera, picture effects, automatic resolution |
| `track.ts` | Shape of the run and exact directions along it |
| `marble.ts` | Glass shader with a sculpture traced inside |
| `scenery.ts` | Sky, cloud sea, clouds, balloons, hoops, landing island, confetti, trail |
| `shading.ts`, `moods.ts` | Shared toy-like shading and the moods |
| `sound.ts` | Sounds, synthesised in the browser |

React ([`App.tsx`](../../frontend/src/components/App.tsx)) holds the state and all text; the world only receives orders (`go`, `launch`, `resolve`, `fail`, `skip`, `revisit`) and reports events.

## Access

- All text and controls are HTML. Every action works with the keyboard.
- With reduced motion switched on there is no ride and no camera flight.
- Without WebGL the app shows the same screens on a plain background.
- Colour is never the only sign: hoops have arrows, shelf marbles have different badge shapes.
- Sound is off until it is switched on.

The other documents in this folder describe the previous interface and are kept for reference.
