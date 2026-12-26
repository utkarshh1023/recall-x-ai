import { motion } from "motion/react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Logo } from "@/components/Layout";
import { useAuth } from "@/lib/auth";

/* The demo uses the sample library that ships with the project. */
const PAGES = [
  { title: "Order service architecture", where: "PDF, page 1", lines: ["Controllers expose REST APIs, services hold the business rules.", "Order events are published to Kafka so that the billing and shipping services stay decoupled.", "Flyway runs the schema migrations at startup."] },
  { title: "Atlas kickoff meeting", where: "Recording, 04:12", lines: ["Neha: The payment provider needs four weeks for approval.", "Rahul: I will prepare the PostgreSQL schema by Friday.", "Priya: The launch date is 15 March 2027."] },
  { title: "Whiteboard photo", where: "Image", lines: ["Three people, one deployable.", "A team of three cannot operate twelve microservices.", "Revisit after launch."] },
];
const DEMOS = [
  { ask: "How does billing hear about a new order?", answer: "The order service publishes an event to Kafka, which keeps billing and shipping decoupled.", page: 0, line: 1 },
  { ask: "Who owns the database schema?", answer: "Rahul. He said he would have the PostgreSQL schema ready by Friday.", page: 1, line: 1 },
  { ask: "Why didn't we use microservices?", answer: "Because a team of three cannot operate twelve microservices.", page: 2, line: 1 },
];

function Demo() {
  const [n, setN] = useState(0);
  const demo = DEMOS[n];
  return (
    <div className="grid items-center gap-10 lg:grid-cols-[minmax(0,27rem)_1fr] lg:gap-6">
      <div>
        <div role="group" aria-label="Example questions" className="space-y-2">
          {DEMOS.map((d, i) => (
            <button key={d.ask} type="button" aria-pressed={i === n} onClick={() => setN(i)}
              className={`block w-full rounded-lg px-4 py-2.5 text-left transition-colors ${i === n ? "bg-raised text-ink" : "text-soft hover:text-ink"}`}>{d.ask}</button>
          ))}
        </div>
        <motion.p key={n} initial={{ opacity: 0 }} animate={{ opacity: 1 }} aria-live="polite" className="mt-5 min-h-24 px-4 text-lg">
          {demo.answer} <span className="inline-flex h-5 min-w-5 items-center justify-center rounded bg-marker px-1 text-xs font-bold text-night">1</span>
        </motion.p>
      </div>
      <div aria-hidden className="relative h-[21rem] sm:h-[24rem]" style={{ perspective: 1300 }}>
        {PAGES.map((p, i) => {
          const front = i === demo.page;
          const order = (i - demo.page + PAGES.length) % PAGES.length;
          return (
            <motion.div key={p.title} initial={false}
              animate={{ x: `${order * 13}%`, y: order * -26, z: order * -130, rotateY: front ? -9 : -18, rotateX: 5, opacity: 1 - order * 0.3 }}
              transition={{ type: "spring", stiffness: 130, damping: 20 }} style={{ zIndex: 5 - order, transformStyle: "preserve-3d" }}
              className="absolute inset-x-2 top-14 max-w-[27rem] rounded-md bg-[#e8ecf4] p-6 text-[#1c2740] shadow-2xl shadow-black/50 lg:left-10">
              <p className="font-display text-lg font-semibold">{p.title}</p><p className="mb-4 text-sm text-[#56637d]">{p.where}</p>
              {p.lines.map((line, j) => (
                <p key={line} className="relative mb-2.5 leading-relaxed">
                  {front && j === demo.line && <motion.span key={n} initial={{ scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ delay: 0.3, duration: 0.45 }}
                    className="absolute -inset-x-1.5 inset-y-0 origin-left rounded-sm bg-marker" />}
                  <span className="relative">{line}</span>
                </p>
              ))}
            </motion.div>
          );
        })}
      </div>
    </div>
  );
}

const PLANS = [
  { name: "Self-hosted", price: "Free", text: "Run it on your own computer. Files, vectors and local models never leave it.", items: ["Every feature", "Your choice of model", "One command to start"], to: "/register", cta: "Create an account" },
  { name: "Cloud", price: "Coming later", text: "The same product, hosted, for people who don't want to run a server.", items: ["Nothing to install", "Encrypted backups", "Export at any time"] },
];

export default function Landing() {
  const { user } = useAuth();
  const start = user ? "/app" : "/register";
  return (
    <div className="mx-auto max-w-6xl overflow-x-clip px-5 md:px-8">
      <header className="flex items-center justify-between py-5">
        <Logo />
        <nav className="flex items-center gap-1.5">
          <a href="#how" className="hidden rounded-lg px-3 py-2 text-soft hover:text-ink sm:block">How it works</a>
          <a href="#pricing" className="hidden rounded-lg px-3 py-2 text-soft hover:text-ink sm:block">Pricing</a>
          <Link to={user ? "/app" : "/login"} className="rounded-lg bg-raised px-3.5 py-2 hover:bg-line">{user ? "Open RecallX" : "Sign in"}</Link>
        </nav>
      </header>
      <main>
        <section className="pb-20 pt-12 md:pt-20">
          <h1 className="max-w-[17ch] text-[clamp(2.6rem,7vw,5rem)] leading-[1.02]">You wrote it down. Now ask for it back.</h1>
          <p className="mt-6 max-w-[56ch] text-lg text-soft">RecallX reads your PDFs, notes, photos and recordings, answers questions from them, and marks the exact line each answer came from.</p>
          <Link to={start} className="mt-8 inline-block rounded-lg btn-primary px-5 py-3 font-semibold text-night">{user ? "Open your library" : "Start your library"}</Link>
          <div className="mt-20"><Demo /></div>
        </section>

        <section id="how" className="grid gap-x-14 gap-y-12 border-t border-line py-20 md:grid-cols-2">
          <h2 className="text-4xl md:col-span-2">What happens to a file</h2>
          {[
            ["It is read, whatever it is", "Text comes out of PDFs and Word files, scans and photos go through text recognition, and recordings become timestamped transcripts."],
            ["It is cut where the topic changes", "Passages stay whole and remember their page, heading or minute, so a citation can point to one place."],
            ["It is searched two ways", "By meaning, which finds paraphrases, and by exact words, which finds error codes and names. A second model then re-reads the best candidates."],
            ["It is linked to the rest", "People, projects and technologies become a graph, so you can see which documents talk about the same thing."],
            ["You decide what is remembered", "RecallX may suggest a memory. It is used only after you approve it, and sensitive subjects are never suggested."],
            ["It can say “I don't know”", "When your files don't contain the answer, you are told so, with the closest documents instead of a guess."],
          ].map(([title, text]) => <div key={title}><h3 className="text-xl">{title}</h3><p className="mt-2 max-w-[52ch] text-soft">{text}</p></div>)}
        </section>

        <section id="pricing" className="border-t border-line py-20">
          <h2 className="text-4xl">Pricing</h2>
          <div className="mt-8 grid gap-5 md:grid-cols-[3fr_2fr]">
            {PLANS.map((p) => (
              <div key={p.name} className={p.to ? "glass rounded-2xl p-7" : "rounded-xl border border-line p-7"}>
                <h3 className="text-xl">{p.name}</h3><p className="mt-1 font-display text-3xl font-semibold">{p.price}</p><p className="mt-3 max-w-[48ch] text-soft">{p.text}</p>
                <ul className="mt-4 list-disc space-y-1 pl-5">{p.items.map((i) => <li key={i}>{i}</li>)}</ul>
                {p.to && <Link to={start} className="mt-6 inline-block rounded-lg btn-primary px-4 py-2 font-semibold text-night">{user ? "Open RecallX" : p.cta}</Link>}
              </div>
            ))}
          </div>
        </section>
      </main>
      <footer className="border-t border-line py-8 text-soft">RecallX AI is an open portfolio project. The demo above uses its sample files.</footer>
    </div>
  );
}
