import { type FormEvent, useState } from "react";
import { FormattedMessage } from "react-intl";
import type { Schemas } from "@barn/contracts";
import { api, ApiError, MAX_DOCUMENT_BYTES } from "../api";
import { useT } from "../i18n";
import { cowHref } from "../route";
import { useLoad } from "../useLoad";
import { ACCEPT, DOCUMENT_CATEGORIES } from "./Cow";

type Status = Schemas["CowStatus"];
const STATUSES: Status[] = ["lactating", "dry", "heifer", "sold", "deceased"];

function ErrorText({ error }: { error: ApiError }) {
  const t = useT();
  return (
    <p role="alert" className="error">
      {t(error.key, error.params, "error.generic")}
    </p>
  );
}

const asError = (err: unknown) =>
  err instanceof ApiError ? err : new ApiError(0, "error.generic");

/** Herd: every cow, a form to add one, and an upload for any cow's documents. */
export function HerdPage() {
  const t = useT();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<"" | Status>("");
  const [cows, reload] = useLoad(
    () => api.cows({ q: q.trim() || undefined, status: status || undefined }),
    `cows:${q.trim()}:${status}`,
  );
  // The full list feeds the upload picker, whatever the filter says.
  const [all, reloadAll] = useLoad(() => api.cows(), "cows:all");

  function changed() {
    reload();
    reloadAll();
  }

  return (
    <main className="page">
      <h1>
        <FormattedMessage id="herd.title" />
      </h1>
      <p className="muted">
        <FormattedMessage id="herd.intro" />
      </p>

      <section className="card" aria-labelledby="herd-list-title">
        <h2 id="herd-list-title">
          {cows.state === "ready" ? (
            <FormattedMessage id="herd.count" values={{ count: cows.data.length }} />
          ) : (
            <FormattedMessage id="herd.title" />
          )}
        </h2>
        <div className="row">
          <label>
            <FormattedMessage id="herd.search" />
            <input type="search" value={q} onChange={(e) => setQ(e.target.value)} />
          </label>
          <label>
            <FormattedMessage id="herd.filter.status" />
            <select value={status} onChange={(e) => setStatus(e.target.value as "" | Status)}>
              <option value="">{t("herd.filter.all")}</option>
              {STATUSES.map((s) => (
                <option key={s} value={s}>
                  {t(`cow.status.${s}`)}
                </option>
              ))}
            </select>
          </label>
        </div>
        {cows.state === "loading" && (
          <p className="muted">
            <FormattedMessage id="common.loading" />
          </p>
        )}
        {cows.state === "error" && <ErrorText error={cows.error} />}
        {cows.state === "ready" && cows.data.length === 0 && (
          <p className="muted">
            <FormattedMessage id="herd.empty" />
          </p>
        )}
        {cows.state === "ready" && cows.data.length > 0 && (
          <div className="table-wrap">
            <table className="herd-table">
              <thead>
                <tr>
                  <th scope="col">{t("herd.col.number")}</th>
                  <th scope="col">{t("herd.col.name")}</th>
                  <th scope="col">{t("herd.col.group")}</th>
                  <th scope="col">{t("herd.col.status")}</th>
                  <th scope="col">{t("herd.col.alerts")}</th>
                  <th scope="col">{t("herd.col.tag")}</th>
                </tr>
              </thead>
              <tbody>
                {cows.data.map((c) => (
                  <tr key={c.cow_id}>
                    <th scope="row">
                      <a href={cowHref(c.cow_id)}>
                        <bdi dir="ltr">{c.farm_number}</bdi>
                      </a>
                    </th>
                    <td>{c.name ? <bdi>{c.name}</bdi> : "-"}</td>
                    <td>{c.group ? <bdi>{c.group}</bdi> : "-"}</td>
                    <td>{t(`cow.status.${c.status}`)}</td>
                    <td>{c.open_alerts ?? 0}</td>
                    <td>{c.active_tag ? <bdi dir="ltr">{c.active_tag}</bdi> : "-"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <div className="columns">
        <AddCow onAdded={changed} />
        <UploadDocument cows={all.state === "ready" ? all.data : []} />
      </div>
    </main>
  );
}

function AddCow({ onAdded }: { onAdded: () => void }) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [added, setAdded] = useState<Schemas["Cow"] | null>(null);
  const [formKey, setFormKey] = useState(0);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (name: string) => String(data.get(name) ?? "").trim();
    const body: Record<string, string> = {
      farm_number: text("farm_number"),
      status: text("status"),
    };
    for (const key of [
      "name",
      "group",
      "breed",
      "sex",
      "birth_date",
      "dam_farm_number",
      "sire",
      "acquired_date",
      "acquired_source",
    ]) {
      if (text(key)) body[key] = text(key);
    }
    setBusy(true);
    setError(null);
    setAdded(null);
    try {
      const cow = await api.createCow(body as Schemas["CowCreate"]);
      setAdded(cow);
      setFormKey((k) => k + 1);
      onAdded();
    } catch (err) {
      setError(asError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-labelledby="add-cow-title">
      <h2 id="add-cow-title">
        <FormattedMessage id="herd.add.title" />
      </h2>
      <form className="form" onSubmit={submit} key={formKey}>
        <label>
          <FormattedMessage id="herd.add.number" />
          <input name="farm_number" required maxLength={32} dir="ltr" />
        </label>
        <label>
          <FormattedMessage id="herd.add.name" />
          <input name="name" />
        </label>
        <label>
          <FormattedMessage id="herd.add.status" />
          <select name="status" defaultValue="lactating">
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {t(`cow.status.${s}`)}
              </option>
            ))}
          </select>
        </label>
        <label>
          <FormattedMessage id="herd.add.group" />
          <input name="group" />
        </label>
        <label>
          <FormattedMessage id="herd.add.breed" />
          <input name="breed" />
        </label>
        <label>
          <FormattedMessage id="herd.add.sex" />
          <select name="sex" defaultValue="female">
            <option value="female">{t("herd.add.sex.female")}</option>
            <option value="male">{t("herd.add.sex.male")}</option>
          </select>
        </label>
        <label>
          <FormattedMessage id="herd.add.birth" />
          <input name="birth_date" type="date" dir="ltr" />
        </label>
        <label>
          <FormattedMessage id="herd.add.dam" />
          <input name="dam_farm_number" dir="ltr" />
        </label>
        <label>
          <FormattedMessage id="herd.add.sire" />
          <input name="sire" />
        </label>
        <label>
          <FormattedMessage id="herd.add.acquired" />
          <input name="acquired_date" type="date" dir="ltr" />
        </label>
        <label>
          <FormattedMessage id="herd.add.source" />
          <input name="acquired_source" />
        </label>
        <button type="submit" className="primary" disabled={busy}>
          <FormattedMessage id={busy ? "herd.add.submitting" : "herd.add.submit"} />
        </button>
      </form>
      {error && <ErrorText error={error} />}
      {added && (
        <p role="status">
          <FormattedMessage
            id="herd.add.done"
            values={{
              number: (
                <bdi key="n" dir="ltr">
                  {added.farm_number}
                </bdi>
              ),
            }}
          />{" "}
          <a href={cowHref(added.cow_id)}>
            <FormattedMessage id="herd.add.open" />
          </a>
        </p>
      )}
    </section>
  );
}

function UploadDocument({ cows }: { cows: Schemas["CowListItem"][] }) {
  const t = useT();
  const [cowId, setCowId] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [category, setCategory] = useState<Schemas["DocumentCategory"]>("vet_report");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [formKey, setFormKey] = useState(0);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!file || !cowId) return;
    if (file.size > MAX_DOCUMENT_BYTES) {
      setError(new ApiError(413, "error.document.too_large", { max_bytes: MAX_DOCUMENT_BYTES }));
      return;
    }
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      await api.uploadDocument(cowId, file, category);
      setDone(cows.find((c) => c.cow_id === cowId)?.farm_number ?? cowId);
      setFile(null);
      setFormKey((k) => k + 1);
    } catch (err) {
      setError(asError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-labelledby="upload-doc-title">
      <h2 id="upload-doc-title">
        <FormattedMessage id="herd.docs.title" />
      </h2>
      <form className="form" onSubmit={submit} key={formKey}>
        <label>
          <FormattedMessage id="herd.docs.cow" />
          <select value={cowId} required onChange={(e) => setCowId(e.target.value)}>
            <option value="">{t("herd.docs.pick")}</option>
            {cows.map((c) => (
              <option key={c.cow_id} value={c.cow_id}>
                {c.farm_number}
                {c.name ? ` · ${c.name}` : ""}
              </option>
            ))}
          </select>
        </label>
        <label>
          <FormattedMessage id="herd.docs.file" />
          <input
            type="file"
            accept={ACCEPT}
            required
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
        </label>
        <label>
          <FormattedMessage id="herd.docs.category" />
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value as Schemas["DocumentCategory"])}
          >
            {DOCUMENT_CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {t(`document.category.${c}`)}
              </option>
            ))}
          </select>
        </label>
        <button type="submit" className="primary" disabled={busy || !file || !cowId}>
          <FormattedMessage id={busy ? "herd.docs.uploading" : "herd.docs.upload"} />
        </button>
      </form>
      {error && <ErrorText error={error} />}
      {done && (
        <p role="status">
          <FormattedMessage
            id="herd.docs.done"
            values={{
              number: (
                <bdi key="n" dir="ltr">
                  {done}
                </bdi>
              ),
            }}
          />
        </p>
      )}
    </section>
  );
}
