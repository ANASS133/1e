import { useState, type FormEvent } from "react";
import {
  CheckCircle2,
  CircleDashed,
  RefreshCw,
  Play,
  Download,
  MailSearch,
  ArrowRight,
} from "lucide-react";
import { api, languages } from "./api";

type Connector = {
  name: string;
  configured: boolean;
  needs: string[];
  managed: boolean;
  can_import: boolean;
  spider: string;
};
export type Catalog = Record<string, Connector>;
type RemoteJob = {
  name: string;
  id: string;
  status: string;
  finished: boolean;
};
type Candidate = { email: string; source: string; score: number };
type Run = (
  path: string,
  body?: object,
  message?: string,
  method?: string,
) => Promise<boolean>;

function Status({ info }: { info: Connector }) {
  const managed = info.managed || info.name.includes("OmkarCloud");
  return (
    <span
      className={"connection-state " + (info.configured ? "available" : "")}
    >
      {info.configured ? <CheckCircle2 /> : <CircleDashed />}
      {info.configured
        ? managed
          ? "Configured"
          : "Installed"
        : "Setup required"}
    </span>
  );
}

export function ConnectorList({
  catalog,
  select,
}: {
  catalog: Catalog;
  select: (key: string) => void;
}) {
  const usage: Record<string, string> = {
    scrapy: "Parse a directory page or an uploaded HTML file.",
    crawlee_python:
      "Process an approved directory snapshot with Python and Beautiful Soup.",
    crawlee_js:
      "Process an approved directory snapshot with Node.js and Cheerio.",
    scrapyd: "Start a deployed Scrapy spider and import completed items.",
    gerapy: "Schedule and monitor the configured client and spider.",
    gosom: "Run a self-hosted search or import a Maps export.",
    omkarcloud: "Search with a server API key or import a Maps export.",
    mailpop: "Review published role mailboxes from a contact page.",
  };
  return (
    <div className="connection-grid">
      {Object.entries(catalog).map(([key, info]) => (
        <button
          type="button"
          className="panel connector"
          key={key}
          onClick={() => select(key)}
        >
          <div className="flex gap-2 items-center justify-between">
            <b>{info.name}</b>
            <ArrowRight />
          </div>
          <p>{usage[key]}</p>
          <Status info={info} />
          {!info.configured && <small>{info.needs.join(", ")}</small>}
        </button>
      ))}
    </div>
  );
}

export function JobManager({
  provider,
  info,
  run,
}: {
  provider: string;
  info: Connector;
  run: Run;
}) {
  const [jobs, list] = useState<RemoteJob[]>(),
    [error, fail] = useState(""),
    [busy, wait] = useState(false);
  const [permission, setPermission] = useState(""),
    [authorized, allow] = useState(false),
    [jobId, started] = useState("");
  const endpoint = "admin/integrations/" + provider + "/jobs";
  const allowed = authorized && permission.trim().length >= 3;
  async function load() {
    wait(true);
    fail("");
    try {
      list(await api(endpoint));
    } catch (e: any) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  async function schedule(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fields = Object.fromEntries(new FormData(e.currentTarget));
    wait(true);
    fail("");
    try {
      const r = await api(endpoint, { ...fields, permission, authorized });
      started(r.id);
      await load();
    } catch (e: any) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  async function ingest(job: RemoteJob) {
    const body = new FormData();
    body.set(
      "options",
      JSON.stringify({
        source: provider,
        locator: job.id,
        permission,
        authorized,
      }),
    );
    wait(true);
    await run(
      "import",
      body,
      "Website import queued. See Workers for progress.",
    );
    wait(false);
  }
  return (
    <div className="panel editor">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <h2>{info.name}</h2>
        <Status info={info} />
      </div>
      {!info.configured ? (
        <p>
          Set {info.needs.join(", ")} in the server environment and restart the
          app.{" "}
          {provider === "gosom"
            ? "File exports work without a running service."
            : ""}
        </p>
      ) : (
        <>
          <p>
            {provider === "gosom"
              ? "One search per job. Email collection is disabled. On Windows, start the local service with Run gosom.bat."
              : provider === "scrapyd"
                ? "For the bundled Windows spider, start Run Scrapyd.bat and place approved HTML pages in data/scrapyd/inbox."
                : "Only the configured spider is available here. Other projects remain private."}
          </p>
          {provider === "gerapy" && !info.can_import && (
            <p>Set SCRAPYD_URL to this client’s node for result imports.</p>
          )}
          <form onSubmit={schedule} className="service-form">
            {provider === "gosom" && (
              <div className="flex gap-2 flex-wrap">
                <input
                  required
                  name="query"
                  minLength={2}
                  maxLength={200}
                  placeholder="Business category and location"
                />
                <select aria-label="Search language" name="language">
                  {Object.entries(languages).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </div>
            )}
            <input
              required
              minLength={3}
              maxLength={220}
              placeholder="Source, license or permission reference"
              value={permission}
              onChange={(e) => setPermission(e.target.value)}
            />
            <label>
              <input
                required
                type="checkbox"
                checked={authorized}
                onChange={(e) => allow(e.target.checked)}
              />
              I have authorization to run this job and use the website results.
            </label>
            <div className="flex gap-2 flex-wrap">
              <button className="btn fill" disabled={busy || !allowed}>
                <Play />
                {provider === "gosom" ? "Start search" : "Run " + info.spider}
              </button>
              <button
                type="button"
                className="btn"
                disabled={busy}
                onClick={load}
              >
                <RefreshCw />
                Refresh jobs
              </button>
            </div>
          </form>
          {jobId && <p>Started job {jobId}. Refresh to check completion.</p>}
          {error && <p role="alert">{error}</p>}
          {jobs?.length === 0 && <p>No jobs found on this service.</p>}
          {jobs?.map((job) => (
            <div key={job.id} className="remote-row">
              <div>
                <b>{job.name}</b>
                <p>{job.id}</p>
              </div>
              <span className="tag">{job.status}</span>
              {job.finished && info.can_import && (
                <button
                  disabled={busy || !allowed}
                  className="btn"
                  onClick={() => ingest(job)}
                >
                  <Download />
                  Import sites
                </button>
              )}
            </div>
          ))}
        </>
      )}
    </div>
  );
}

export function MailpopReview({ info, run }: { info: Connector; run: Run }) {
  const [items, review] = useState<Candidate[]>(),
    [error, fail] = useState(""),
    [busy, wait] = useState(false);
  const [chosen, select] = useState<Candidate>(),
    [ref, record] = useState("");
  async function extract(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    wait(true);
    fail("");
    review(undefined);
    select(undefined);
    const body = new FormData(e.currentTarget);
    if (!(body.get("file") as File)?.size) body.delete("file");
    body.set("authorized", "true");
    try {
      const data = await api("admin/mailpop", body);
      record(String(body.get("permission")));
      review(data.items);
    } catch (e: any) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!chosen) return;
    wait(true);
    const body = {
      ...Object.fromEntries(new FormData(e.currentTarget)),
      source: (chosen.source + " · " + ref).slice(0, 196),
      email: chosen.email,
      basis: "Designated inquiry",
      authorized: true,
    };
    if (await run("contacts", body, "Saved as an unsubscribed contact.")) {
      review(items?.filter((c) => c.email !== chosen.email));
      select(undefined);
    }
    wait(false);
  }
  return (
    <div className="panel editor">
      <div className="flex items-center justify-between gap-2">
        <h2>Mailpop review</h2>
        <Status info={info} />
      </div>
      <p>
        Review same-domain role addresses published as email links. An address
        or score alone does not grant fundraising permission.
      </p>
      {!info.configured ? (
        <p>Install {info.needs.join(", ")} and restart.</p>
      ) : (
        <>
          <form
            onSubmit={extract}
            className="service-form"
            onChange={() => {
              review(undefined);
              select(undefined);
            }}
          >
            <input
              type="url"
              name="locator"
              placeholder="Original HTTPS contact page"
              maxLength={200}
              required
            />
            <label>
              Optional HTML snapshot
              <input type="file" name="file" accept=".html,.htm" />
            </label>
            <small>
              Upload a saved page for offline review. Otherwise the server
              checks DATA_HOSTS and robots.txt before retrieval.
            </small>
            <input
              required
              name="permission"
              placeholder="Permission reference"
              minLength={3}
              maxLength={220}
            />
            <label>
              <input type="checkbox" required />I have permission to review this
              organization’s inquiry page.
            </label>
            <div>
              <button disabled={busy} className="btn fill">
                <MailSearch />
                {busy ? "Working…" : "Review addresses"}
              </button>
            </div>
          </form>
          {error && <p role="alert">{error}</p>}
          {items?.length === 0 && (
            <p>No more matching role addresses to review.</p>
          )}
          {items?.map((c) => (
            <div key={c.email} className="remote-row">
              <div>
                <b>{c.email}</b>
                <p>{c.source}</p>
              </div>
              <small>Score {c.score}</small>
              <button className="btn" disabled={busy} onClick={() => select(c)}>
                Review
              </button>
            </div>
          ))}
          {chosen && (
            <form className="service-form" onSubmit={save} key={chosen.email}>
              <b>{chosen.email}</b>
              <input
                name="category"
                placeholder="Designated inquiry category"
                required
                maxLength={120}
              />
              <select name="language" aria-label="Contact language">
                {Object.entries(languages).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
              <label>
                <input type="checkbox" required />I verified that this address
                is explicitly designated for the stated inquiry.
              </label>
              <button disabled={busy} className="btn fill">
                Save without subscription
              </button>
            </form>
          )}
        </>
      )}
    </div>
  );
}
