import {
  useState,
  useEffect,
  useRef,
  type FormEvent,
  type ReactNode,
} from "react";
import {
  Globe2,
  ChevronDown,
  Share2,
  Heart,
  ArrowUpRight,
  LockKeyhole,
  UsersRound,
  HandHeart,
  Plus,
  Menu,
  X,
  Copy,
  MailOpen,
  Check,
  ArrowRight,
  ShieldCheck,
} from "lucide-react";
import { api, date, languages, useLive, type Language } from "./api";
import { text } from "./copy";

type Data = {
  amount: number;
  donations: number;
  contributors: number;
  goal: number;
  checkout: boolean;
  provider: string;
  live: boolean;
  privacy: string;
  updates: { title: string; body: string; created: number }[];
};
const params = new URLSearchParams(location.search);
const pages = ["overview", "story", "updates", "faq"];
const action = params.has("unsubscribe")
  ? "unsubscribe"
  : params.has("confirm")
    ? "confirm"
    : null;
export function Logo() {
  return (
    <a href="/" className="brand" dir="ltr">
      <img width="42" height="40" src="/icon.svg" alt="" />
      The €1 Project
    </a>
  );
}
function Modal({
  close,
  title,
  children,
  label,
}: {
  close: () => void;
  title: string;
  children: ReactNode;
  label: string;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = dialog.current!;
    d.showModal();
    return () => d.close();
  }, []);
  return (
    <dialog
      ref={dialog}
      onCancel={close}
      onClick={(e) => {
        if (e.target === dialog.current) close();
      }}
      aria-label={title}
    >
      <div className="pop">
        <button className="close" aria-label={label} onClick={close}>
          <X />
        </button>
        <h2>{title}</h2>
        {children}
      </div>
    </dialog>
  );
}

export default function Public() {
  const initial = params.get("lang") || localStorage.getItem("lang") || "en";
  const [language, lang] = useState<Language>(
    Object.hasOwn(languages, initial) ? (initial as Language) : "en",
  );
  const t = text[language],
    ar = language === "ar";
  const [data, setData] = useState<Data>();
  const { stats, live } = useLive<Data>();
  const numbers = stats || data;
  const local = (key: string) => {
    const translated = key.replaceAll(
      "Stripe",
      numbers?.provider ||
        {
          en: "the payment provider",
          de: "der Zahlungsdienst",
          fr: "le prestataire de paiement",
          ar: "مزوّد الدفع",
        }[language],
    );
    return (
      translated.charAt(0).toLocaleUpperCase(language) + translated.slice(1)
    );
  };
  const closed = {
    en: "Payments are not open yet",
    de: "Zahlungen sind noch nicht möglich",
    fr: "Les paiements ne sont pas encore ouverts",
    ar: "الدفع غير متاح حاليًا",
  };
  const [drop, setDrop] = useState(""),
    [active, setActive] = useState(location.hash.slice(1) || "overview");
  const [modal, show] = useState<string>(action || params.get("return") || "");
  const [amount, setAmount] = useState("1"),
    [anon, setAnon] = useState(true);
  const [busy, wait] = useState(false),
    [error, fail] = useState(""),
    [copied, copy] = useState(false),
    [notice, note] = useState("");
  const shareUrl = location.origin + "/?lang=" + language;
  const money = (c: number) =>
    new Intl.NumberFormat(language, {
      style: "currency",
      currency: "EUR",
      minimumFractionDigits: c % 100 ? 2 : 0,
    }).format(c / 100);
  useEffect(() => {
    document.documentElement.lang = language;
    document.documentElement.dir = ar ? "rtl" : "ltr";
    localStorage.setItem("lang", language);
    const controller = { active: true };
    api("public?language=" + language)
      .then((res) => {
        if (controller.active) setData(res);
      })
      .catch(() => fail(t.error));
    return () => {
      controller.active = false;
    };
  }, [language]);
  useEffect(() => {
    const scroll = () =>
      setActive(
        pages
          .filter(
            (id) =>
              (document.getElementById(id)?.getBoundingClientRect().top ??
                200) < 150,
          )
          .pop() || "overview",
      );
    const hide = () => setDrop("");
    window.addEventListener("scroll", scroll);
    window.addEventListener("click", hide);
    if (params.has("return") || action) history.replaceState(null, "", "/");
    return () => {
      window.removeEventListener("scroll", scroll);
      window.removeEventListener("click", hide);
    };
  }, []);
  function open(view: string) {
    setDrop("");
    show(view);
    copy(false);
    fail("");
    if (view === "gift" || view === "custom") {
      setAmount(view === "gift" ? "1" : "");
      setAnon(true);
    }
  }
  const close = () => open("");
  async function payment(e: FormEvent) {
    e.preventDefault();
    wait(true);
    try {
      const result = await api("checkout", {
        amount: Math.round(Number(amount) * 100),
        language,
        anonymous: anon,
      });
      location.assign(result.url);
    } catch {
      fail(t.error);
    } finally {
      wait(false);
    }
  }
  async function subscribe(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    wait(true);
    const form = e.currentTarget;
    try {
      const r = await api("subscribe", {
        email: new FormData(form).get("email"),
        language,
        consent: true,
      });
      note(r.preview ? t.preview : t.sent);
      form.reset();
    } catch {
      note(t.error);
    } finally {
      wait(false);
    }
  }
  async function consent() {
    wait(true);
    try {
      await api("consent", { action, token: params.get(action!) });
      open("done");
    } catch {
      fail(t.invalid);
    } finally {
      wait(false);
    }
  }
  const nav = (
    <nav>
      {pages.map((id, i) => (
        <a
          key={id}
          href={"#" + id}
          className={active === id ? "current" : ""}
          onClick={() => setDrop("")}
        >
          {t.nav[i]}
        </a>
      ))}
    </nav>
  );
  const gift = (
    <button className="pill primary" onClick={() => open("gift")}>
      <Heart size={21} strokeWidth={2.2} />
      {t.give}
    </button>
  );
  const giving = modal === "gift" || modal === "custom";
  const pct = numbers?.goal
    ? Math.min(100, (numbers.amount / numbers.goal) * 100)
    : 0;
  const titles: Record<string, string> = {
    share: t.share,
    privacy: t.privacy,
    unsubscribe: t.unsubscribe,
    confirm: t.confirm,
    done: t.done,
    success: local(t.returned),
    cancel: t.cancel,
  };
  return (
    <div className={"public lang-" + language} id="overview">
      <header>
        <div className="wrap bar">
          <Logo />
          {nav}
          <div className="actions" onClick={(e) => e.stopPropagation()}>
            <button
              className="lang"
              onClick={() => setDrop(drop === "lang" ? "" : "lang")}
              aria-expanded={drop === "lang"}
            >
              <Globe2 size={19} />
              {language.toUpperCase()}
              <ChevronDown size={15} />
            </button>
            {drop === "lang" && (
              <div className="language-menu">
                {Object.entries(languages).map(([id, name]) => (
                  <button
                    key={id}
                    onClick={() => {
                      lang(id as Language);
                      setDrop("");
                    }}
                  >
                    {name}
                    {id === language && <Check size={16} />}
                  </button>
                ))}
              </div>
            )}
            <button
              className="share"
              aria-label={t.share}
              onClick={() => open("share")}
            >
              <Share2 size={17} />
              <span>{t.share}</span>
            </button>
            <button
              aria-label="Menu"
              className="mobile"
              onClick={() => setDrop(drop === "menu" ? "" : "menu")}
            >
              <Menu />
            </button>
            {drop === "menu" && <div className="nav-menu">{nav}</div>}
          </div>
        </div>
      </header>
      <main>
        <section className="wrap hero">
          <div className="appeal">
            <div className="eyebrow">
              <svg
                viewBox="0 0 34 32"
                width="33"
                height="32"
                fill="none"
                stroke="#f6ac00"
                strokeWidth="3.6"
                strokeLinecap="round"
              >
                <path d="M4 22 14 23M8 8 17 16M23 3 24 13" />
              </svg>
              {t.eyebrow}
            </div>
            <h1>
              {t.headline}
              <br />
              <em>
                {t.accent}
                <svg
                  viewBox="0 0 405 23"
                  preserveAspectRatio="none"
                  aria-hidden="true"
                >
                  <path
                    d="M4 18Q132 -6 341 6L402 13Q406 15 395 16C247 10 130 10 5 22Q0 22 4 18Z"
                    fill="#ffce35"
                  />
                </svg>
              </em>
            </h1>
            <p className="intro">{t.intro}</p>
            <div className="ctas">
              {gift}
              <button className="pill secondary" onClick={() => open("custom")}>
                {t.other}
                <ArrowUpRight size={21} />
              </button>
            </div>
            <div className="secure">
              <LockKeyhole size={15} />
              {numbers?.checkout ? local(t.secure) : closed[language]}
            </div>
          </div>
          <img
            className="art"
            src="/home.png"
            width="1536"
            height="1024"
            alt=""
            fetchPriority="high"
          />
        </section>
        <section className="wrap totals" aria-label={t.progress}>
          <div className="meter">
            <div className="flex items-center justify-between gap-3">
              <div className="raised">
                <b>{numbers ? money(numbers.amount) : "—"}</b> {t.raised}
              </div>
              {!!numbers?.goal && (
                <span>
                  {t.goal} {money(numbers.goal)}
                </span>
              )}
              {live && (
                <span className="live">
                  <i />
                  {t.live}
                </span>
              )}
            </div>
            <div
              className="track"
              role="progressbar"
              aria-label={t.progress}
              aria-valuenow={numbers?.goal ? Math.round(pct) : undefined}
            >
              <i style={{ width: pct + "%" }} />
            </div>
          </div>
          <div className="metric">
            <span>
              <HandHeart />
            </span>
            <div>
              <b>{numbers?.donations ?? "—"}</b>
              {t.gifts}
            </div>
          </div>
          <div className="metric">
            <span>
              <UsersRound />
            </span>
            <div>
              <b>{numbers?.contributors ?? "—"}</b>
              {t.people}
            </div>
          </div>
        </section>
        {numbers?.checkout && !numbers.live && (
          <div className="disclosure">{t.test}</div>
        )}
        <div className="disclosure">
          <ShieldCheck size={17} />
          {t.personal}
        </div>
        {error && !modal && (
          <p role="alert" className="text-center">
            {error}
          </p>
        )}
        <section className="wrap section split" id="story">
          <div>
            <small>01 / {t.nav[1]}</small>
            <h2>{t.story}</h2>
          </div>
          <div>
            <h3>{t.storyIntro}</h3>
            <p>{t.storyBody}</p>
            <button className="link" onClick={() => open("share")}>
              {t.share}
              <Share2 size={17} />
            </button>
          </div>
        </section>
        <section className="wrap section split" id="updates">
          <div>
            <small>02 / {t.nav[2]}</small>
            <h2>{t.updates}</h2>
            {data?.updates.length ? (
              data.updates.map((u, i) => (
                <article key={i}>
                  <small>{date(u.created, language)}</small>
                  <h3>{u.title}</h3>
                  <p>{u.body}</p>
                </article>
              ))
            ) : (
              <p>{t.empty}</p>
            )}
          </div>
          <form className="newsletter" onSubmit={subscribe}>
            <MailOpen size={30} />
            <h3>{t.news}</h3>
            <input
              type="email"
              required
              name="email"
              placeholder={t.email}
              aria-label={t.email}
            />
            <label>
              <input type="checkbox" required />
              {t.consent}
            </label>
            <button disabled={busy} className="pill primary">
              {t.subscribe}
              <ArrowRight size={18} />
            </button>
            {notice && <p role="status">{notice}</p>}
          </form>
        </section>
        <section className="wrap section split" id="faq">
          <div>
            <small>03 / {t.nav[3]}</small>
            <h2>{t.faq}</h2>
          </div>
          <div>
            {t.questions.map(([q, a]) => (
              <details key={q}>
                <summary>
                  {q}
                  <Plus size={20} />
                </summary>
                <p>{local(a)}</p>
              </details>
            ))}
          </div>
        </section>
      </main>
      <footer>
        <div className="wrap flex items-center justify-between flex-wrap gap-5">
          <Logo />
          <button onClick={() => open("privacy")}>{t.privacy}</button>
          <a href="/admin">{t.admin}</a>
          {gift}
        </div>
      </footer>
      {modal && (
        <Modal
          close={close}
          title={giving ? t.donate : titles[modal] || ""}
          label={t.close}
        >
          {giving && (
            <form onSubmit={payment}>
              <p>{t.personal}</p>
              <label className="amount">
                {t.amount}
                <input
                  type="number"
                  value={amount}
                  placeholder="€"
                  required
                  min="1"
                  max="10000"
                  step="0.01"
                  autoFocus={modal === "custom"}
                  onChange={(e) => setAmount(e.target.value)}
                />
              </label>
              <div className="amounts">
                {[1, 5, 10, 20].map((n) => (
                  <button
                    type="button"
                    key={n}
                    className={+amount === n ? "chosen" : ""}
                    onClick={() => setAmount(String(n))}
                  >
                    {money(n * 100)}
                  </button>
                ))}
              </div>
              <label>
                <input
                  type="checkbox"
                  checked={anon}
                  onChange={(e) => setAnon(e.target.checked)}
                />
                {t.anon}
              </label>
              {!numbers?.checkout ? (
                <p className="warning">{t.disabled}</p>
              ) : !numbers.live ? (
                <p className="warning">{t.test}</p>
              ) : null}
              <button
                className="primary pill w-full"
                disabled={busy || !numbers?.checkout}
              >
                {numbers?.checkout ? local(t.pay) : t.donate}
                <ArrowUpRight size={19} />
              </button>
            </form>
          )}
          {modal === "privacy" && (
            <>
              <p>{local(t.policy)}</p>
              {numbers?.privacy && (
                <a className="link" href={"mailto:" + numbers.privacy}>
                  {numbers.privacy}
                </a>
              )}
            </>
          )}
          {modal === "share" && (
            <>
              <p>{t.intro}</p>
              <input
                readOnly
                aria-label="URL"
                value={shareUrl}
                onClick={(e) => e.currentTarget.select()}
              />
              <button
                className="pill primary mt-5"
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(shareUrl);
                    copy(true);
                  } catch {
                    fail(t.error);
                  }
                }}
              >
                {copied ? <Check /> : <Copy />}
                {copied ? t.copied : t.copy}
              </button>
            </>
          )}
          {action === modal && (
            <button className="pill primary" disabled={busy} onClick={consent}>
              {titles[modal]}
            </button>
          )}
          {["done", "success", "cancel"].includes(modal) && (
            <button className="pill primary" onClick={close}>
              {t.close}
            </button>
          )}
          {error && <p role="alert">{error}</p>}
        </Modal>
      )}
    </div>
  );
}
