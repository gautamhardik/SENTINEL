'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, isBackendOnline, predictTransaction } from '../lib/api';
import { reasonsOf, TransactionFacts, verdictOf } from '../lib/mapper';
import { Draft, METHODS, Problems, check, firstDraft, surprise, toPayload, weightOf } from '../lib/payment';
import { PredictionResponse } from '../lib/types';
import type { Sound } from '../world/sound';
import type { RunResult, World } from '../world/world';
import { Details } from './Details';
import { Speaker } from './Icons';
import { Result } from './Result';
import { Ride } from './Ride';
import { Workshop } from './Workshop';

type Stage = 'home' | 'workshop' | 'run' | 'finish';

/** A payment that was sent, kept with everything that is needed to show its result again. */
export interface Sent {
  response: PredictionResponse;
  facts: TransactionFacts;
  draft: Draft;
}

const SHELF = 7;
const HOOP_COUNT = 5; // the model gives at most five reasons
const TITLE = 'Let it roll.';

const outcomeOf = ({ response, facts }: Sent): RunResult => ({
  impacts: reasonsOf(response.explanation.top_risk_drivers, facts).map((r) => r.impact),
  ending: verdictOf(response).ending,
});

export function App() {
  const canvas = useRef<HTMLCanvasElement>(null);
  const world = useRef<World | null>(null);
  const sound = useRef<Sound | null>(null);
  const [ready, setReady] = useState<'loading' | 'world' | 'flat'>('loading');
  const [portraits, setPortraits] = useState<string[]>([]);
  const [stage, setStage] = useState<Stage>('home');
  const [draft, setDraft] = useState<Draft>(firstDraft);
  const [problems, setProblems] = useState<Problems>({});
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [sent, setSent] = useState<Sent | null>(null);
  const [shelf, setShelf] = useState<Sent[]>([]);
  const [riding, setRiding] = useState<Sent | null>(null); // the payment on the track, once it is scored
  const [hoop, setHoop] = useState(-1);
  const [error, setError] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);
  const [soundOn, setSoundOn] = useState(false);
  const [calm, setCalm] = useState(false);
  // The world loads while the app is already usable; this tells it where the person is by then.
  const soundIsOn = useRef(false);
  const now = useRef({ stage, draft, sent });
  useEffect(() => {
    now.current = { stage, draft, sent };
  });
  // The button that was pressed disappears with its screen, so the focus has to follow to the next one.
  const arrived = useRef(false);
  useEffect(() => {
    if (!arrived.current) {
      arrived.current = true;
      return;
    }
    const target = { home: '.home h1', workshop: '.workshop', run: '.ride button', finish: '.ticket h2' }[stage];
    // The new screen becomes visible a picture or two later; before that it cannot take the focus.
    let tries = 0;
    const timer = setInterval(() => {
      const element = document.querySelector<HTMLElement>(target);
      element?.focus({ preventScroll: true });
      if ((element && document.activeElement === element) || ++tries >= 40) clearInterval(timer);
    }, 50);
    return () => clearInterval(timer);
  }, [stage]);

  // ---------------------------------------------------------------- the 3D world

  useEffect(() => {
    let gone = false;
    let observer: ResizeObserver | null = null;
    let stop = () => {};
    const element = canvas.current;

    const load = async () => {
      const calmly = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      setCalm(calmly);
      if (!element) return;
      const { World } = await import('../world/world');
      if (gone) return;
      const made = new World(element, calmly);
      stop = () => made.dispose();
      observer = new ResizeObserver(() => made.resize(element.clientWidth, element.clientHeight));
      observer.observe(element);
      made.resize(element.clientWidth, element.clientHeight);
      setPortraits(made.portraits());
      await made.prepare();
      if (gone) return;
      made.events.hoop = setHoop;
      made.events.passed = () => setHoop(HOOP_COUNT);
      made.events.landed = () => setStage('finish');
      made.events.returned = () => setStage('workshop');
      const { stage: at, draft: wanted, sent: last } = now.current;
      made.setMarble(wanted.method, weightOf(wanted.amount), true);
      if (at === 'workshop') made.go('workshop');
      if (at === 'finish' && last) made.revisit(outcomeOf(last));
      made.start();
      if (sound.current && soundIsOn.current) made.sound = sound.current;
      setReady('world');
      // Set last: a payment sent before this point is handled without the ride.
      world.current = made;
    };
    // Without WebGL the app works the same way, only without the ride.
    load().catch(() => {
      if (!gone) setReady('flat');
    });
    void isBackendOnline().then((online) => !gone && setOffline(!online));

    const move = (e: PointerEvent) =>
      world.current?.point((e.clientX / window.innerWidth) * 2 - 1, 1 - (e.clientY / window.innerHeight) * 2);
    // A hidden tab stops the pictures, so it has to stop the rolling noise too.
    const hush = () => (document.hidden ? sound.current?.pause() : soundIsOn.current && sound.current?.resume());
    window.addEventListener('pointermove', move);
    document.addEventListener('visibilitychange', hush);
    return () => {
      gone = true;
      window.removeEventListener('pointermove', move);
      document.removeEventListener('visibilitychange', hush);
      observer?.disconnect();
      stop();
      world.current = null;
      sound.current?.close();
      sound.current = null;
    };
  }, []);

  const toggleSound = async () => {
    const next = !soundOn;
    if (next && !sound.current) {
      const { Sound } = await import('../world/sound');
      sound.current = new Sound();
    }
    sound.current?.resume();
    if (!next) sound.current?.roll(0);
    if (world.current) world.current.sound = next ? sound.current : null;
    if (next) sound.current?.tick(5);
    soundIsOn.current = next;
    setSoundOn(next);
  };
  const tick = (step = 0) => soundOn && sound.current?.tick(step);

  // ---------------------------------------------------------------- actions

  const change = useCallback((next: Draft) => {
    setOffline(false);
    setDraft((before) => {
      if (soundOn && before.amount !== next.amount) sound.current?.inflate(weightOf(next.amount));
      if (soundOn && before.method !== next.method) sound.current?.swap();
      return next;
    });
    setProblems({});
    setError(null);
    world.current?.setMarble(next.method, weightOf(next.amount));
  }, [soundOn]);

  const openWorkshop = () => {
    tick(3);
    setHoop(-1);
    setStage('workshop');
    world.current?.go('workshop');
  };

  const openHome = () => {
    if (stage === 'run') return;
    tick();
    setStage('home');
    world.current?.go('home');
  };

  const roll = async (what: Draft) => {
    const found = check(what);
    setProblems(found);
    if (Object.keys(found).length) {
      if (stage !== 'workshop') openWorkshop();
      if (found.fromBank || found.toBank || found.received || found.time) setDetailsOpen(true);
      return;
    }
    setDetailsOpen(false);
    setError(null);
    setHoop(-1);
    setRiding(null);
    setStage('run');
    const ride = world.current; // null while the 3D world is still loading or missing
    ride?.launch();
    try {
      const payload = toPayload(what);
      const response = await predictTransaction(payload);
      const done: Sent = {
        response, draft: what, 
        facts: { paymentFormat: METHODS[what.method].name, timestamp: payload.Timestamp, earlier: response.earlier_transactions },
      };
      const outcome = outcomeOf(done);
      setSent(done);
      setRiding(done);
      setShelf((before) => [done, ...before].slice(0, SHELF));
      setOffline(false);
      if (ride) ride.resolve(outcome);
      else {
        // The world may have finished loading while the answer was on its way.
        world.current?.setMarble(what.method, weightOf(what.amount), true);
        world.current?.revisit(outcome);
        setStage('finish');
      }
    } catch (problem) {
      const status = problem instanceof ApiError ? problem.status : -1;
      setError(problem instanceof ApiError ? problem.message : 'Something went wrong. Please try again.');
      setOffline(status === 0 || status >= 500);
      if (ride) ride.fail();
      else {
        world.current?.go('workshop');
        setStage('workshop');
      }
    }
  };

  const revisit = (item: Sent) => {
    tick(2);
    setSent(item);
    setDraft(item.draft);
    setStage('finish');
    world.current?.setMarble(item.draft.method, weightOf(item.draft.amount), true);
    world.current?.revisit(outcomeOf(item));
  };

  const ending = stage === 'finish' && sent ? verdictOf(sent.response).ending : null;

  return (
    <div className="app" data-stage={stage} data-ending={ending ?? undefined} data-view={ready}>
      <canvas ref={canvas} className="world" aria-hidden="true" />

      <header className="bar">
        <button type="button" className="mark" onClick={openHome} disabled={stage === 'run'}>
          <span className="mark-ball" aria-hidden="true" />Sentinel
        </button>
        {shelf.length > 0 && stage !== 'run' && stage !== 'home' && (
          <nav className="shelf" aria-label="Payments you sent">
            {shelf.map((item) => {
              const { ending: end, title } = verdictOf(item.response);
              return (
                <button
                  key={item.response.request_id} type="button" onClick={() => revisit(item)} data-ending={end}
                  aria-current={stage === 'finish' && item === sent ? 'true' : undefined}
                  aria-label={`${METHODS[item.draft.method].name}, ${item.draft.amount} ${item.draft.currency}: ${title}`}
                >
                  <Portrait src={portraits[item.draft.method]} />
                </button>
              );
            })}
          </nav>
        )}
        <button type="button" className="round" onClick={() => void toggleSound()} aria-pressed={soundOn} aria-label="Sound">
          <Speaker on={soundOn} />
        </button>
      </header>

      <main>
        <section className="screen home" data-on={stage === 'home'} inert={stage !== 'home'}>
          <h1 aria-label={TITLE} tabIndex={-1}>
            {TITLE.split(' ').map((word, w) => (
              <span key={w} aria-hidden="true" className="word">
                {Array.from(word).map((letter, i) => <span key={i} style={{ '--i': w * 3 + i } as React.CSSProperties}>{letter}</span>)}
              </span>
            ))}
          </h1>
          <div className="pitch">
            <p>Turn a payment into a marble and send it down the run. A fraud model decides how the ride ends, and every hoop on the way is one of its reasons.</p>
            <button type="button" className="go" onClick={openWorkshop}>Make a marble</button>
          </div>
        </section>

        <Workshop
          on={stage === 'workshop'} draft={draft} change={change} problems={problems} portraits={portraits}
          error={error} offline={offline} onRoll={() => void roll(draft)}
          onSurprise={() => { tick(7); change(surprise(draft)); }}
          onDetails={() => { tick(); setDetailsOpen(true); }}
          onSpin={(dx, dy) => world.current?.flick(dx, dy)} onPoke={() => { tick(9); world.current?.bump(); }}
        />
        <Ride on={stage === 'run'} still={calm || ready !== 'world'} hoop={hoop} sent={riding} onSkip={() => world.current?.skip()} />
        <Result
          on={stage === 'finish'} sent={sent} onAgain={() => sent && void roll(sent.draft)} onChange={openWorkshop}
          onNew={() => { change(surprise(draft)); openWorkshop(); }}
        />
      </main>

      <Details open={detailsOpen} draft={draft} change={change} problems={problems} onClose={() => setDetailsOpen(false)} />
      <p className="small-print">Scored by a model trained on 176 million simulated bank payments.</p>
    </div>
  );
}

export function Portrait({ src }: { src?: string }) {
  // eslint-disable-next-line @next/next/no-img-element -- drawn in the browser as a data URL; nothing to optimise
  return src ? <img src={src} alt="" draggable={false} /> : <span className="plain-ball" aria-hidden="true" />;
}
