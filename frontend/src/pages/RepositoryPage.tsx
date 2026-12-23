import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { IssueState } from "../api/types";
import { ErrorBanner } from "../components/ErrorBanner";
import { Spinner } from "../components/Spinner";
import { formatDate, formatNumber } from "../format";
import { useAsync } from "../hooks/useAsync";

type Tab = "issues" | "pull-requests" | "commits";
const TABS: { id: Tab; label: string }[] = [
  { id: "issues", label: "Issues" },
  { id: "pull-requests", label: "Pull requests" },
  { id: "commits", label: "Commits" },
];

export function RepositoryPage() {
  const { owner = "", repo = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const tab: Tab = TABS.some((t) => t.id === params.get("tab")) ? (params.get("tab") as Tab) : "issues";

  const details = useAsync((signal) => api.repository(owner, repo, signal), [owner, repo]);
  const counts = useAsync((signal) => api.issueCounts(owner, repo, signal), [owner, repo]);
  const info = details.data?.data;

  return (
    <div className="page">
      <p className="small">
        <Link to={`/repositories?owner=${encodeURIComponent(owner)}`}>← {owner}</Link>
      </p>
      <h1>
        {owner}/{repo}
      </h1>
      {details.loading && <Spinner />}
      <ErrorBanner error={details.error} onRetry={details.reload} />
      {info && (
        <section className="card" aria-label="Overview">
          <p>{info.description ?? <span className="muted">No description.</span>}</p>
          <dl className="facts">
            <div><dt>Language</dt><dd>{info.language ?? "n/a"}</dd></div>
            <div><dt>Stars</dt><dd>{formatNumber(info.stars)}</dd></div>
            <div><dt>Forks</dt><dd>{formatNumber(info.forks)}</dd></div>
            <div><dt>License</dt><dd>{info.license ?? "none"}</dd></div>
            <div><dt>Default branch</dt><dd>{info.default_branch}</dd></div>
            <div><dt>Last push</dt><dd>{formatDate(info.last_pushed_at)}</dd></div>
            {counts.data && (
              <>
                <div><dt>Open issues</dt><dd>{formatNumber(counts.data.data.open)}</dd></div>
                <div><dt>Closed issues</dt><dd>{formatNumber(counts.data.data.closed)}</dd></div>
              </>
            )}
          </dl>
          {info.topics.length > 0 && (
            <p>
              {info.topics.map((t) => (
                <span className="badge" key={t}>{t}</span>
              ))}
            </p>
          )}
          <a href={info.url} target="_blank" rel="noopener noreferrer">Open on GitHub ↗</a>
        </section>
      )}

      {info && (
        <>
          <div className="tabs" role="tablist">
            {TABS.map((t) => (
              <button
                key={t.id}
                role="tab"
                aria-selected={tab === t.id}
                className={tab === t.id ? "tab active" : "tab"}
                onClick={() => setParams({ tab: t.id })}
              >
                {t.label}
              </button>
            ))}
          </div>
          {tab === "issues" && <Issues owner={owner} repo={repo} />}
          {tab === "pull-requests" && <PullRequests owner={owner} repo={repo} />}
          {tab === "commits" && <Commits owner={owner} repo={repo} />}
        </>
      )}
    </div>
  );
}

function StateSelect({ value, onChange }: { value: IssueState; onChange: (s: IssueState) => void }) {
  return (
    <label className="inline-label">
      State
      <select value={value} onChange={(e) => onChange(e.target.value as IssueState)}>
        <option value="open">open</option>
        <option value="closed">closed</option>
        <option value="all">all</option>
      </select>
    </label>
  );
}

function Issues({ owner, repo }: { owner: string; repo: string }) {
  const [state, setState] = useState<IssueState>("open");
  const list = useAsync((signal) => api.issues(owner, repo, state, 20, signal), [owner, repo, state]);
  const rows = list.data?.data ?? [];
  return (
    <div role="tabpanel" aria-label="Issues">
      <StateSelect value={state} onChange={setState} />
      {list.loading && <Spinner />}
      <ErrorBanner error={list.error} onRetry={list.reload} />
      {list.data && rows.length === 0 && <p className="muted">No {state === "all" ? "" : state} issues.</p>}
      <ul className="rows">
        {rows.map((i) => (
          <li key={i.number}>
            <a href={i.url} target="_blank" rel="noopener noreferrer">#{i.number} {i.title}</a>
            <div className="muted small">
              {i.state} · {i.author ?? "unknown"} · {formatDate(i.created_at)} · {i.comments} comments
              {i.labels.map((l) => <span className="badge" key={l}>{l}</span>)}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

function PullRequests({ owner, repo }: { owner: string; repo: string }) {
  const [state, setState] = useState<IssueState>("open");
  const list = useAsync((signal) => api.pullRequests(owner, repo, state, 20, signal), [owner, repo, state]);
  const rows = list.data?.data ?? [];
  return (
    <div role="tabpanel" aria-label="Pull requests">
      <StateSelect value={state} onChange={setState} />
      {list.loading && <Spinner />}
      <ErrorBanner error={list.error} onRetry={list.reload} />
      {list.data && rows.length === 0 && <p className="muted">No pull requests.</p>}
      <ul className="rows">
        {rows.map((p) => (
          <li key={p.number}>
            <a href={p.url} target="_blank" rel="noopener noreferrer">#{p.number} {p.title}</a>
            <div className="muted small">
              <span className={`badge badge-${p.state}`}>{p.draft ? "draft" : p.state}</span> {p.author ?? "unknown"} · {p.head} → {p.base} · {formatDate(p.created_at)}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Commits({ owner, repo }: { owner: string; repo: string }) {
  const list = useAsync((signal) => api.commits(owner, repo, 20, signal), [owner, repo]);
  const rows = list.data?.data ?? [];
  return (
    <div role="tabpanel" aria-label="Commits">
      {list.loading && <Spinner />}
      <ErrorBanner error={list.error} onRetry={list.reload} />
      {list.data && rows.length === 0 && <p className="muted">No commits.</p>}
      <ul className="rows">
        {rows.map((c) => (
          <li key={c.sha}>
            <a href={c.url} target="_blank" rel="noopener noreferrer">{c.message}</a>
            <div className="muted small">
              <code>{c.sha}</code> · {c.author_login ?? c.author_name} · {formatDate(c.date)}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
