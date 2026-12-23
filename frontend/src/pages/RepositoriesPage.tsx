import { FormEvent, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { ErrorBanner } from "../components/ErrorBanner";
import { Spinner } from "../components/Spinner";
import { formatDate, formatNumber, parseRepoRef } from "../format";
import { useAsync } from "../hooks/useAsync";

export function RepositoriesPage() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const owner = params.get("owner") ?? "";
  const [text, setText] = useState(owner);
  const [formError, setFormError] = useState("");

  const list = useAsync(owner ? (signal) => api.repositories(owner, 50, signal) : null, [owner]);

  function submit(event: FormEvent) {
    event.preventDefault();
    const value = text.trim();
    if (!value) {
      setFormError("Type a user, an organization, or owner/repo.");
      return;
    }
    setFormError("");
    const ref = parseRepoRef(value);
    if (ref) {
      navigate(`/repositories/${encodeURIComponent(ref[0])}/${encodeURIComponent(ref[1])}`);
    } else if (/^[A-Za-z0-9._-]{1,100}$/.test(value)) {
      setParams({ owner: value });
    } else {
      setFormError("That is not a valid GitHub name. Use letters, numbers, - _ and . only.");
    }
  }

  const repositories = list.data?.data ?? [];

  return (
    <div className="page">
      <h1>Repositories</h1>
      <form className="inline-form" onSubmit={submit}>
        <label htmlFor="owner">GitHub user, organization or owner/repo</label>
        <input id="owner" value={text} onChange={(e) => setText(e.target.value)} placeholder="modelcontextprotocol" autoComplete="off" />
        <button className="primary" type="submit">
          Search
        </button>
      </form>
      {formError && <p className="form-error" role="alert">{formError}</p>}

      {list.loading && <Spinner />}
      <ErrorBanner error={list.error} onRetry={list.reload} />
      {list.data && repositories.length === 0 && <p className="muted">{owner} has no public repositories.</p>}
      {repositories.length > 0 && (
        <table className="table">
          <caption className="sr-only">Repositories of {owner}</caption>
          <thead>
            <tr>
              <th>Name</th>
              <th>Description</th>
              <th>Language</th>
              <th className="num">Stars</th>
              <th>Updated</th>
            </tr>
          </thead>
          <tbody>
            {repositories.map((r) => (
              <tr key={r.name}>
                <td>
                  <Link to={`/repositories/${encodeURIComponent(owner)}/${encodeURIComponent(r.name)}`}>{r.name}</Link>
                  {r.archived && <span className="badge">archived</span>}
                  {r.fork && <span className="badge">fork</span>}
                </td>
                <td className="muted">{r.description}</td>
                <td>{r.language}</td>
                <td className="num">{formatNumber(r.stars)}</td>
                <td>{formatDate(r.updated_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
