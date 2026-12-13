import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import {
  Activity,
  ArrowUpRight,
  BarChart3,
  BookOpen,
  Check,
  ChevronLeft,
  ChevronRight,
  Contact,
  Database,
  Download,
  FileText,
  Filter,
  Globe2,
  Heart,
  LayoutDashboard,
  LogOut,
  Mail,
  Megaphone,
  Menu,
  Moon,
  Plus,
  Search,
  Settings,
  Sun,
  Users,
  X,
  ShieldOff,
  Trash2,
  RotateCw,
  Send,
} from "lucide-react";
import { api, date, languages, useLive } from "./api";
import {
  type Catalog,
  ConnectorList,
  JobManager,
  MailpopReview,
} from "./Integrations";
import { Logo } from "./Public";
import "./admin.css";

const sections = [
  ["Overview", LayoutDashboard, ""],
  ["Data Sources", Database, ""],
  ["Discovered Websites", Globe2, "sites"],
  ["Contact Database", Contact, "contacts"],
  ["Subscribers", Users, "subscribers"],
  ["Fundraising Campaigns", Megaphone, "campaigns"],
  ["Donations", Heart, "donations"],
  ["Analytics", BarChart3, ""],
  ["Email Templates", Mail, "templates"],
  ["Workers", Activity, "jobs"],
  ["Logs", FileText, "logs"],
  ["Exports", Download, ""],
  ["Settings", Settings, ""],
  ["Project Updates", BookOpen, "news"],
] as const;
type Row = Record<string, any>;
type Run = (
  path: string,
  form?: object,
  message?: string,
  method?: string,
) => Promise<boolean>;
const currency = (n: number) =>
  new Intl.NumberFormat("en", { style: "currency", currency: "EUR" }).format(
    n / 100,
  );
const pretty = (s: string) =>
  s.replaceAll("_", " ").replace(/^./, (m) => m.toUpperCase());
const order: Record<string, string[]> = {
  sites: [
    "host",
    "url",
    "source",
    "country",
    "region",
    "language",
    "category",
    "permission",
    "created",
  ],
  contacts: [
    "email",
    "category",
    "source",
    "language",
    "status",
    "verification",
    "created",
  ],
  subscribers: [
    "email",
    "status",
    "verification",
    "language",
    "requested",
    "confirmed",
    "consent_version",
    "source",
  ],
  donations: [
    "amount",
    "refunded",
    "status",
    "anonymous",
    "language",
    "paid_at",
    "created",
  ],
  campaigns: ["subject", "language", "status", "delivery", "created", "body"],
  jobs: [
    "kind",
    "status",
    "source",
    "engine",
    "position",
    "accepted",
    "attempts",
    "error",
    "permission",
    "created",
  ],
  templates: ["subject", "language", "body", "created"],
  logs: ["action", "detail", "created"],
  mail: ["kind", "status", "contact_id", "campaign_id", "sent_at", "created"],
  news: ["title", "language", "body", "created"],
  suppressions: ["reason", "created"],
};
const fields: Record<string, string[]> = {
  sites: ["source", "country", "region", "category", "language"],
  contacts: ["status", "language", "category", "verification"],
  subscribers: ["language", "status", "verification"],
  donations: ["status", "language"],
  campaigns: ["language", "status"],
  jobs: ["kind", "status"],
  templates: ["language"],
  mail: ["kind", "status"],
  news: ["language"],
};
const downloads = ["contacts", "subscribers", "sites", "donations", "mail"];
const lng = (
  <select name="language" aria-label="Language">
    {Object.entries(languages).map(([k, v]) => (
      <option key={k} value={k}>
        {v}
      </option>
    ))}
  </select>
);
function format(k: string, v: any): ReactNode {
  if (v === null || v === undefined || v === "") return "—";
  if (["created", "requested", "confirmed", "paid_at", "sent_at"].includes(k))
    return <time title={new Date(v * 1000).toLocaleString()}>{date(v)}</time>;
  if (["amount", "refunded"].includes(k)) return currency(v);
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (k === "status" || k === "verification")
    return <span className={"tag " + v}>{v}</span>;
  if (k === "url")
    return (
      <a className="blue" href={v} target="_blank" rel="noreferrer">
        {v}
      </a>
    );
  if (typeof v === "object")
    return (
      Object.entries(v)
        .map(([key, n]) => key + " " + n)
        .join(", ") || "—"
    );
  if (String(v).length > 75)
    return (
      <details>
        <summary>{v.slice(0, 55)}…</summary>
        {v}
      </details>
    );
  return v;
}
function Records({
  table,
  run,
  version,
}: {
  table: string;
  run: Run;
  version: number;
}) {
  const [data, set] = useState<{ items: Row[]; total: number }>(),
    [error, fail] = useState(""),
    [page, go] = useState(1),
    [advanced, toggle] = useState(false);
  const [filters, filter] = useState<Record<string, string>>({});
  const query = new URLSearchParams({
    ...filters,
    page: String(page),
  }).toString();
  const endpoint = "admin/records/" + table + "?" + query;
  useEffect(() => {
    let alive = true;
    const refresh = () =>
      api(endpoint)
        .then((d) => {
          if (alive) {
            set(d);
            fail("");
          }
        })
        .catch((e) => {
          if (alive) fail(e.message);
        });
    const timer = setTimeout(refresh, 150),
      interval = setInterval(refresh, 9000);
    return () => {
      alive = false;
      clearTimeout(timer);
      clearInterval(interval);
    };
  }, [endpoint, version]);
  function controls(r: Row) {
    if (table === "contacts" || table === "subscribers")
      return (
        <>
          {r.status !== "suppressed" && (
            <button
              title="Suppress"
              onClick={() =>
                confirm("Block all mail for this address?") &&
                run("suppress", { email: r.email }, "Address suppressed")
              }
            >
              <ShieldOff />
            </button>
          )}
          <button
            title="Delete"
            onClick={() =>
              confirm(
                "Delete this contact and retain a suppression identifier?",
              ) &&
              run("contacts/" + r.id, undefined, "Contact deleted", "DELETE")
            }
          >
            <Trash2 />
          </button>
        </>
      );
    if (table === "jobs" && r.status === "failed")
      return (
        <button onClick={() => run("retry/" + r.id, {}, "Job requeued")}>
          <RotateCw /> Retry
        </button>
      );
    if (table === "templates")
      return (
        <>
          <button
            onClick={() =>
              run(
                "test",
                { subject: r.subject, language: r.language, body: r.body },
                "Test queued",
              )
            }
          >
            <Mail /> Test
          </button>
          <button
            className="blue"
            onClick={() =>
              confirm(
                "Send this template to eligible " +
                  r.language.toUpperCase() +
                  " subscribers?",
              ) && run("campaigns/" + r.id, {}, "Campaign queued")
            }
          >
            <Send /> Send
          </button>
        </>
      );
    if (table === "news")
      return (
        <button
          title="Remove update"
          onClick={() =>
            confirm("Remove this update?") &&
            run("news/" + r.id, undefined, "Update removed", "DELETE")
          }
        >
          <Trash2 />
        </button>
      );
  }
  function change(k: string, value: string) {
    filter({ ...filters, [k]: value });
    go(1);
  }
  const cols = order[table],
    actions = ["contacts", "subscribers", "jobs", "templates", "news"].includes(
      table,
    );
  return (
    <div className="panel records">
      <div className="tools">
        <label className="find">
          <Search size={16} />
          <input
            type="search"
            aria-label="Search"
            placeholder={
              ["contacts", "subscribers"].includes(table)
                ? "Exact email, category or source"
                : "Search records"
            }
            value={filters.q || ""}
            onChange={(e) => change("q", e.target.value)}
          />
        </label>
        {fields[table] && (
          <button className="btn" onClick={() => toggle(!advanced)}>
            <Filter />
            Filters
          </button>
        )}
        {downloads.includes(table) && (
          <a
            className="btn"
            href={"/api/" + endpoint + "&export=true"}
            download
          >
            <Download />
            CSV
          </a>
        )}
      </div>
      {advanced && (
        <div className="tools border-t border-current/10">
          {fields[table].map((k) => (
            <input
              key={k}
              aria-label={pretty(k)}
              placeholder={pretty(k)}
              value={filters[k] || ""}
              onChange={(e) => change(k, e.target.value)}
            />
          ))}
          <button
            className="btn"
            onClick={() => {
              filter({});
              go(1);
            }}
          >
            Clear
          </button>
        </div>
      )}
      {error ? (
        <p role="alert">{error}</p>
      ) : (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>ID</th>
                {actions && <th>Actions</th>}
                {cols.map((k) => (
                  <th key={k}>{pretty(k)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data?.items.map((r) => (
                <tr key={r.id}>
                  <td>{r.id}</td>
                  {actions && (
                    <td>
                      <div className="row-controls">{controls(r)}</div>
                    </td>
                  )}
                  {cols.map((k) => (
                    <td key={k}>{format(k, r[k])}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          {!data?.items.length && (
            <div className="empty">
              <Database />
              {!data
                ? "Loading…"
                : Object.values(filters).some(Boolean)
                  ? "No matching records"
                  : "No records yet"}
            </div>
          )}
        </div>
      )}
      <div className="pagination">
        <span>{data?.total ?? 0} records</span>
        <button
          disabled={page <= 1}
          onClick={() => go(page - 1)}
          aria-label="Previous page"
        >
          <ChevronLeft />
        </button>{" "}
        {page} / {Math.max(1, Math.ceil((data?.total || 0) / 20))}{" "}
        <button
          disabled={page * 20 >= (data?.total || 0)}
          onClick={() => go(page + 1)}
          aria-label="Next page"
        >
          <ChevronRight />
        </button>
      </div>
    </div>
  );
}

function Discovery({ settings, run }: { settings: Row; run: Run }) {
  const [catalog, setCatalog] = useState<Catalog>({});
  const [view, setView] = useState("Import websites");
  const [initial, pick] = useState("file");
  const [error, fail] = useState("");
  useEffect(() => {
    api<Catalog>("admin/integrations")
      .then(setCatalog)
      .catch((e) => fail(e.message));
  }, []);
  const select = (key: string) => {
    if (key === "mailpop") {
      setView("Mailpop review");
      return;
    }
    pick(key);
    setView("Import websites");
  };
  return (
    <>
      <div className="flex items-center gap-2 flex-wrap">
        {["Import websites", "Integrations", "Mailpop review"].map((tab) => (
          <button
            key={tab}
            className={"btn " + (view === tab ? "fill" : "")}
            aria-pressed={view === tab}
            onClick={() => {
              setView(tab);
              pick("file");
            }}
          >
            {tab}
          </button>
        ))}
      </div>
      {error && <p role="alert">{error}</p>}
      {view === "Integrations" && (
        <ConnectorList catalog={catalog} select={select} />
      )}
      {view === "Mailpop review" && catalog.mailpop && (
        <MailpopReview info={catalog.mailpop} run={run} />
      )}
      {view === "Import websites" && (
        <Importer
          key={initial}
          settings={settings}
          run={run}
          catalog={catalog}
          initial={initial}
        />
      )}
    </>
  );
}

function Importer({
  settings,
  run,
  contacts = false,
  catalog = {},
  initial = "file",
}: {
  settings: Row;
  run: Run;
  contacts?: boolean;
  catalog?: Catalog;
  initial?: string;
}) {
  const engines = ["scrapy", "crawlee_python", "crawlee_js"];
  const [source, choose] = useState(
    engines.includes(initial) ? "directory" : initial,
  );
  const [engine, setEngine] = useState(
    engines.includes(initial) ? initial : "scrapy",
  );
  const [format, changeFormat] = useState(
    engines.includes(initial) ? "html" : "csv",
  );
  const [htmlFile, markHtml] = useState(false);
  const upload = source === "file" || source.endsWith("_file");
  const isHtml = !contacts && (upload ? htmlFile : format === "html");
  const service = catalog[source];
  function switchSource(key: string) {
    choose(key);
    markHtml(false);
    changeFormat(
      key === "geofabrik"
        ? "pbf"
        : key === "tranco"
          ? "zip"
          : ["directory", "nonprofit"].includes(key)
            ? "html"
            : "csv",
    );
  }
  const locator: Record<string, string> = {
    commoncrawl: "CC-MAIN-YYYY-NN example.org",
    osm: "Country code, e.g. FR",
    wikidata: "Wikidata class, e.g. Q3918",
    omkarcloud: "Business category and location",
  };
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget,
      values = new FormData(form),
      options: any = Object.fromEntries(values);
    delete options.file;
    options.authorized = true;
    options.contacts = contacts;
    options.source = source;
    options.defaults = {};
    for (const k of fields.sites.slice(1)) {
      options.defaults[k] = options["default_" + k] || "";
      delete options["default_" + k];
    }
    const body = new FormData();
    body.set("options", JSON.stringify(options));
    if (upload) body.set("file", values.get("file")!);
    if (await run("import", body, "Import queued. Track it in Workers.")) {
      form.reset();
      switchSource("file");
    }
  }
  return (
    <>
      <div className="panel editor">
        <h2>{contacts ? "Import authorized contacts" : "Discover websites"}</h2>
        <p>
          {contacts
            ? "A column named email is required for structured files. Imported contacts stay unsubscribed."
            : "Collect website addresses only. Discovery never creates contacts."}
        </p>
        {!contacts && (
          <select
            aria-label="Data source"
            value={source}
            onChange={(e) => switchSource(e.target.value)}
          >
            {Object.entries(settings.sources || {}).map(([k, v]) => (
              <option value={k} key={k}>
                {String(v)}
              </option>
            ))}
          </select>
        )}
        {["gosom", "omkarcloud"].includes(source) && (
          <div>
            <button
              type="button"
              className="btn"
              onClick={() => switchSource(source + "_file")}
            >
              <Download />
              Use an existing export
            </button>
          </div>
        )}
        {source === "omkarcloud" && !service?.configured && (
          <p>
            Set OMKARCLOUD_KEY in the server environment for live searches. CSV,
            XLSX and JSON exports are available offline.
          </p>
        )}
        {service?.managed ? (
          <JobManager key={source} provider={source} info={service} run={run} />
        ) : (
          <form key={source} onSubmit={submit} className="service-form">
            {upload ? (
              <>
                <input
                  aria-label="Upload file"
                  type="file"
                  name="file"
                  required
                  accept={
                    contacts
                      ? ".csv,.xlsx,.json,.txt,.jsonl"
                      : source.endsWith("_file")
                        ? ".csv,.xlsx,.json,.jsonl"
                        : ".csv,.xlsx,.json,.txt,.jsonl,.pbf,.zip,.html"
                  }
                  onChange={(e) =>
                    markHtml(
                      !!e.target.files?.[0]?.name
                        .toLowerCase()
                        .endsWith(".html"),
                    )
                  }
                />
                {isHtml && (
                  <input
                    required
                    name="locator"
                    type="url"
                    placeholder="Original HTTPS directory URL"
                  />
                )}
                {source.endsWith("_file") && (
                  <small>
                    Use an export with a website column. Only website and
                    category or location fields are retained after processing.
                  </small>
                )}
              </>
            ) : (
              <>
                <input
                  required
                  name="locator"
                  placeholder={locator[source] || "Approved HTTPS dataset URL"}
                />
                {!locator[source] && (
                  <select
                    key={source}
                    name="format"
                    aria-label="Format"
                    value={format}
                    onChange={(e) => changeFormat(e.target.value)}
                  >
                    {[
                      "csv",
                      "json",
                      "xlsx",
                      "txt",
                      "jsonl",
                      "pbf",
                      "html",
                      "zip",
                    ].map((f) => (
                      <option key={f}>{f}</option>
                    ))}
                  </select>
                )}
              </>
            )}
            {isHtml && (
              <>
                <select
                  name="engine"
                  aria-label="Directory engine"
                  value={engine}
                  onChange={(e) => setEngine(e.target.value)}
                >
                  {engines.map((key) => (
                    <option
                      key={key}
                      value={key}
                      disabled={catalog[key]?.configured === false}
                    >
                      {catalog[key]?.name || key}
                    </option>
                  ))}
                </select>
                <small>
                  One page per import. Only external website links are
                  collected.
                </small>
              </>
            )}
            {!contacts && (
              <details>
                <summary>Filters and field mapping</summary>
                <p>
                  Use an exact filter, or provide a default where the source
                  omits a field.
                </p>
                <div className="mapping">
                  {fields.sites.slice(1).map((f) => (
                    <div key={f}>
                      <input name={f} placeholder={pretty(f) + " filter"} />
                      <input
                        name={"default_" + f}
                        placeholder={"Default " + f}
                      />
                    </div>
                  ))}
                  <input name="column" placeholder="URL column (url)" />
                  <input name="prefix" placeholder="JSON path (item)" />
                  <input name="selector" placeholder="Directory CSS selector" />
                </div>
              </details>
            )}
            <input
              name="permission"
              required
              minLength={3}
              maxLength={220}
              placeholder="Source, license or permission reference"
            />
            <label>
              <input type="checkbox" required />I have permission to process
              this data and have reviewed its terms.
            </label>
            <div>
              <button
                className="btn fill"
                disabled={
                  (source === "omkarcloud" && !service?.configured) ||
                  (isHtml && catalog[engine]?.configured === false)
                }
              >
                <Plus />
                {source === "omkarcloud" ? "Queue API search" : "Queue import"}
              </button>
            </div>
          </form>
        )}
      </div>
    </>
  );
}

function Editor({ run, news = false }: { run: Run; news?: boolean }) {
  const [body, write] = useState(""),
    [subject, title] = useState(""),
    [language, lang] = useState("en");
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (
      await run(
        news ? "news" : "templates",
        { subject, body, language },
        news ? "Update published" : "Template saved",
      )
    ) {
      title("");
      write("");
    }
  }
  return (
    <div className="pair">
      <form className="panel editor" onSubmit={submit}>
        <h2>{news ? "Publish an update" : "New template"}</h2>
        <select
          value={language}
          aria-label="Language"
          onChange={(e) => lang(e.target.value)}
        >
          {lng.props.children}
        </select>
        <input
          placeholder={news ? "Title" : "Subject"}
          maxLength={160}
          value={subject}
          onChange={(e) => title(e.target.value)}
          required
        />
        <textarea
          placeholder="Plain text"
          required
          maxLength={10000}
          rows={6}
          value={body}
          onChange={(e) => write(e.target.value)}
        />
        <button className="btn fill">
          {news ? "Publish" : "Save template"}
        </button>
      </form>
      <div className="panel editor">
        <h2>Preview</h2>
        <div dir={language === "ar" ? "rtl" : "ltr"}>
          <strong>{subject}</strong>
          <p className="whitespace-pre-wrap my-4">{body}</p>
          {!news && (
            <small>
              {
                (
                  {
                    en: "Unsubscribe",
                    fr: "Se désinscrire",
                    de: "Abmelden",
                    ar: "إلغاء الاشتراك",
                  } as Row
                )[language]
              }{" "}
              · The €1 Project
            </small>
          )}
        </div>
      </div>
    </div>
  );
}
function Graph({
  title,
  data = {},
}: {
  title: string;
  data?: Record<string, number>;
}) {
  const total = Object.values(data).reduce((a, b) => a + b, 0);
  return (
    <div className="panel graph">
      <h2>{title}</h2>
      {!total ? (
        <p>No activity yet</p>
      ) : (
        Object.entries(data).map(([k, n]) => (
          <div key={k}>
            <span>
              {pretty(k)}
              <b>{n}</b>
            </span>
            <progress value={n} max={total} />
          </div>
        ))
      )}
    </div>
  );
}
function Dashboard({
  settings,
  logout,
}: {
  settings: Row;
  logout: () => void;
}) {
  const [section, sectionTo] = useState(0),
    [version, refresh] = useState(0),
    [toast, tell] = useState(""),
    [mobile, menu] = useState(false);
  const [dark, theme] = useState(localStorage.adminTheme === "dark"),
    [extra, more] = useState(""),
    [initial, load] = useState<Row>({});
  const { stats, live } = useLive<Row>(true);
  const d = stats || initial;
  useEffect(() => {
    api("admin/stats")
      .then(load)
      .catch((e) => tell(e.message));
  }, [version]);
  useEffect(() => {
    if (toast) {
      const id = setTimeout(() => tell(""), 5000);
      return () => clearTimeout(id);
    }
  }, [toast]);
  const run: Run = async (path, body, message, method) => {
    try {
      await api("admin/" + path, body, method);
      tell(message || "Saved");
      refresh((n) => n + 1);
      return true;
    } catch (e: any) {
      tell(e.message);
      return false;
    }
  };
  const [name, , table] = sections[section];
  const records = (key: string) => (
    <Records key={key} table={key} run={run} version={version} />
  );
  function visit(i: number) {
    sectionTo(i);
    menu(false);
    more("");
    window.scrollTo(0, 0);
  }
  const metrics = [
    ["Raised", currency(d.amount || 0), 6],
    ["Websites", d.sites, 2],
    ["Contacts", d.contacts, 3],
    ["Eligible subscribers", d.eligible, 4],
  ] as const;
  return (
    <div className={"admin " + (dark ? "dark" : "")}>
      <aside className={mobile ? "open" : ""}>
        <Logo />
        <button
          aria-label="Close navigation"
          className="toggle"
          onClick={() => menu(false)}
        >
          <X />
        </button>
        <nav>
          {sections.map(([label, Icon], i) => (
            <button
              className={section === i ? "active" : ""}
              key={label}
              onClick={() => visit(i)}
            >
              <Icon />
              {label}
            </button>
          ))}
        </nav>
        <button
          onClick={async () => {
            if (await run("logout", {})) logout();
          }}
        >
          <LogOut />
          Sign out
        </button>
      </aside>
      <main>
        <header>
          <button
            className="toggle"
            aria-label="Open navigation"
            onClick={() => menu(true)}
          >
            <Menu />
          </button>
          <span>Administration</span>
          <div className="flex gap-5 items-center">
            <small>{live ? "● Live" : "Connecting…"}</small>
            <a href="/" title="Public site">
              <ArrowUpRight />
            </a>
            <button
              aria-label="Switch theme"
              onClick={() => {
                localStorage.adminTheme = dark ? "light" : "dark";
                theme(!dark);
              }}
            >
              {dark ? <Sun /> : <Moon />}
            </button>
          </div>
        </header>
        <section key={section}>
          <h1>{name}</h1>
          {[0, 7].includes(section) && (
            <>
              <div className="kpis">
                {metrics.map(([label, value, target]) => (
                  <button
                    key={label}
                    className="panel"
                    onClick={() => visit(target)}
                  >
                    <ArrowUpRight />
                    {label}
                    <b>{value ?? "—"}</b>
                  </button>
                ))}
              </div>
              <div className="pair">
                <Graph title="Email delivery" data={d.delivery} />
                <Graph title="Worker jobs" data={d.jobs} />
              </div>
              {section === 7 ? (
                <>
                  <div className="pair">
                    <Graph title="Website sources" data={d.sources} />
                    <Graph title="Contact languages" data={d.languages} />
                    <Graph title="Domain verification" data={d.verification} />
                    <Graph
                      title="Subscriber status"
                      data={{
                        Eligible: d.eligible || 0,
                        "Confirmed, awaiting MX":
                          (d.subscribers || 0) - (d.eligible || 0),
                      }}
                    />
                  </div>
                  <h2>Delivery history</h2>
                  {records("mail")}
                </>
              ) : (
                <>
                  <h2>Recent activity</h2>
                  {records("logs")}
                </>
              )}
            </>
          )}
          {section === 1 && (
            <>
              <Discovery settings={settings} run={run} />
              <p>
                OpenStreetMap and Geofabrik data ©{" "}
                <a
                  className="blue"
                  href="https://www.openstreetmap.org/copyright"
                >
                  OpenStreetMap contributors · ODbL
                </a>
              </p>
            </>
          )}
          {section === 3 && (
            <>
              <div className="flex gap-2 flex-wrap">
                {["Add contact", "Import list", "Suppressions"].map((key) => (
                  <button
                    className="btn"
                    key={key}
                    onClick={() => more(extra === key ? "" : key)}
                  >
                    <Plus />
                    {key}
                  </button>
                ))}
              </div>
              {extra === "Add contact" && (
                <form
                  className="panel editor"
                  onSubmit={async (e) => {
                    e.preventDefault();
                    const form = e.currentTarget;
                    if (
                      await run(
                        "contacts",
                        {
                          ...Object.fromEntries(new FormData(form)),
                          authorized: true,
                        },
                        "Contact saved without subscription",
                      )
                    )
                      more("");
                  }}
                >
                  <input
                    name="email"
                    type="email"
                    required
                    placeholder="Email"
                  />
                  <input required name="category" placeholder="Category" />
                  {lng}
                  <select name="basis" aria-label="Basis">
                    <option>Authorized</option>
                    <option>Designated inquiry</option>
                    <option>Voluntary</option>
                  </select>
                  <input
                    name="source"
                    minLength={3}
                    required
                    placeholder="Permission or designated inquiry source"
                  />
                  <label>
                    <input type="checkbox" required />I confirm this address may
                    be stored for this purpose.
                  </label>
                  <button className="btn fill">Save contact</button>
                </form>
              )}
              {extra === "Import list" && (
                <Importer contacts run={run} settings={settings} />
              )}
              {extra === "Suppressions" && (
                <>
                  <form
                    className="panel editor"
                    onSubmit={async (e) => {
                      e.preventDefault();
                      const form = e.currentTarget;
                      if (
                        await run(
                          "suppress",
                          Object.fromEntries(new FormData(form)),
                          "Address blocked",
                        )
                      )
                        form.reset();
                    }}
                  >
                    <input
                      type="email"
                      required
                      name="email"
                      placeholder="Email to block"
                    />
                    <button className="btn fill">Block address</button>
                  </form>
                  {records("suppressions")}
                </>
              )}
            </>
          )}
          {section === 4 && (
            <p>
              Only subscribers who confirmed fundraising consent, passed MX
              verification and remain unsuppressed can receive campaigns.
            </p>
          )}
          {section === 5 && (
            <div>
              <button className="btn fill" onClick={() => visit(8)}>
                <Plus />
                Create from template
              </button>
            </div>
          )}
          {section === 6 && (
            <p>
              Payments in euros before processing fees. Checkout mode ·{" "}
              {settings.payments}
            </p>
          )}
          {(section === 8 || section === 13) && (
            <Editor run={run} news={section === 13} />
          )}
          {section === 9 && (
            <p>
              {settings.workers} · Failed jobs can resume from their last
              checkpoint.
            </p>
          )}
          {table && records(table)}
          {section === 11 && (
            <div className="panel editor">
              <p>
                CSV exports contain private data. Use table filters for narrower
                exports.
              </p>
              {downloads.map((k) => (
                <a
                  key={k}
                  download
                  href={"/api/admin/records/" + k + "?export=true"}
                  className="btn"
                >
                  <Download />
                  {pretty(k)}
                </a>
              ))}
            </div>
          )}
          {section === 12 && (
            <div className="panel editor">
              <p>
                Deployment settings are read from the server environment.
                Restart services after changes.
              </p>
              {Object.entries(settings)
                .filter(([k]) => k !== "sources")
                .map(([k, v]) => (
                  <div
                    key={k}
                    className="flex justify-between flex-wrap gap-3 border-b border-current/10 py-2"
                  >
                    <b>{pretty(k)}</b>
                    <span>{String(v) || "Unset"}</span>
                  </div>
                ))}
            </div>
          )}
        </section>
      </main>
      {toast && (
        <button role="status" className="toast" onClick={() => tell("")}>
          {toast}
          <X />
        </button>
      )}
    </div>
  );
}

export default function Admin() {
  const [settings, set] = useState<Row | null>(),
    [error, fail] = useState(""),
    [busy, wait] = useState(false);
  const fetchSettings = () =>
    api("admin/settings")
      .then(set)
      .catch(() => set(null));
  useEffect(() => {
    document.title = "Administration · The €1 Project";
    fetchSettings();
  }, []);
  async function login(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    wait(true);
    try {
      await api("login", Object.fromEntries(new FormData(e.currentTarget)));
      await fetchSettings();
    } catch (e: any) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  if (settings === undefined) return null;
  if (settings)
    return <Dashboard settings={settings} logout={() => set(null)} />;
  return (
    <div className="admin signin">
      <form className="editor panel" onSubmit={login}>
        <Logo />
        <h1>Administrator sign in</h1>
        <input
          type="password"
          name="password"
          autoComplete="current-password"
          aria-label="Password"
          placeholder="Password"
          required
        />
        <button disabled={busy} className="btn fill">
          <Check />
          Sign in
        </button>
        {error && <p role="alert">{error}</p>}
      </form>
    </div>
  );
}
