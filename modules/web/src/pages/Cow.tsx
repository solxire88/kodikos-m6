import { type FormEvent, type ReactNode, useState } from "react";
import { FormattedMessage, useIntl } from "react-intl";
import type { Schemas } from "@barn/contracts";
import { api, ApiError, MAX_DOCUMENT_BYTES } from "../api";
import { TIME_ZONE, useLocalized, useT } from "../i18n";
import { alertHref, overviewHref } from "../route";
import { type Loaded, useLoad } from "../useLoad";

type Props = { cowId: string };

const NOTE_CATEGORIES: Schemas["NoteCategory"][] = [
  "health",
  "reproduction",
  "feeding",
  "behaviour",
  "management",
  "other",
];
export const DOCUMENT_CATEGORIES: Schemas["DocumentCategory"][] = [
  "vet_report",
  "lab_result",
  "insemination_certificate",
  "pedigree_certificate",
  "treatment_record",
  "photo",
  "other",
];
export const ACCEPT = "application/pdf,image/jpeg,image/png,image/webp,text/plain";

function useDates() {
  const intl = useIntl();
  return {
    date: (iso: string) => intl.formatDate(iso, { dateStyle: "medium", timeZone: "UTC" }),
    dateTime: (iso: string) =>
      intl.formatDate(iso, { dateStyle: "medium", timeStyle: "short", timeZone: TIME_ZONE }),
  };
}

function ErrorText({ error }: { error: ApiError }) {
  const t = useT();
  return (
    <p role="alert" className="error">
      {t(error.key, error.params, "error.generic")}
    </p>
  );
}

function Loading() {
  return (
    <p className="muted">
      <FormattedMessage id="common.loading" />
    </p>
  );
}

export function CowPage({ cowId }: Props) {
  const [cow] = useLoad(() => api.cow(cowId), cowId);
  const [timeline, reloadTimeline] = useLoad(() => api.timeline(cowId), cowId);

  return (
    <main className="page">
      <a href={overviewHref} className="back">
        <FormattedMessage id="cow.back" />
      </a>
      <h1>
        <FormattedMessage
          id="overview.cow_label"
          values={{
            number: (
              <bdi key="n" dir="ltr">
                {cowId}
              </bdi>
            ),
          }}
        />
        {cow.state === "ready" && cow.data.name && (
          <bdi className="muted cow-name">{cow.data.name}</bdi>
        )}
      </h1>

      {cow.state === "loading" && <Loading />}
      {cow.state === "error" && <ErrorText error={cow.error} />}
      {cow.state === "ready" && (
        <>
          <RecordSummary cow={cow.data} />
          <div className="columns">
            <Timeline timeline={timeline} />
            <div>
              <Notes cowId={cowId} onChange={reloadTimeline} />
              <Documents cowId={cowId} onChange={reloadTimeline} />
            </div>
          </div>
        </>
      )}
    </main>
  );
}

function RecordSummary({ cow }: { cow: Schemas["Cow"] }) {
  const t = useT();
  const dates = useDates();
  const [tags] = useLoad(() => api.tags(cow.cow_id), cow.cow_id);
  const activeTags = tags.state === "ready" ? tags.data.filter((tag) => !tag.valid_to) : [];

  const rows: [string, ReactNode][] = [
    ["cow.field.status", t(`cow.status.${cow.status}`)],
    ["cow.field.farm_number", <bdi dir="ltr">{cow.farm_number}</bdi>],
    ["cow.field.group", cow.group ?? null],
    ["cow.field.breed", cow.breed ?? null],
    ["cow.field.birth_date", cow.birth_date ? dates.date(cow.birth_date) : null],
    ["cow.field.parity", cow.parity ?? null],
    ["cow.field.days_in_milk", cow.days_in_milk ?? null],
    ["cow.field.repro_status", cow.repro_status ? t(`cow.repro.${cow.repro_status}`) : null],
    [
      "cow.field.expected_calving",
      cow.expected_calving_date ? dates.date(cow.expected_calving_date) : null,
    ],
    [
      "cow.field.tags",
      activeTags.length > 0
        ? activeTags.map((tag) => (
            <bdi key={tag.id} dir="ltr" className="tag">
              {tag.tag_id}
            </bdi>
          ))
        : null,
    ],
  ];

  return (
    <section className="card" aria-labelledby="record-title">
      <h2 id="record-title">
        <FormattedMessage id="cow.record.title" />
      </h2>
      <dl className="record">
        {rows.map(([key, value]) => (
          <div key={key}>
            <dt>{t(key)}</dt>
            <dd>{value ?? <span className="muted">—</span>}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

function Timeline({ timeline }: { timeline: Loaded<Schemas["TimelineEntry"][]> }) {
  const t = useT();
  const localized = useLocalized();
  const dates = useDates();
  return (
    <section className="card" aria-labelledby="timeline-title">
      <h2 id="timeline-title">
        <FormattedMessage id="cow.timeline.title" />
      </h2>
      {timeline.state === "loading" && <Loading />}
      {timeline.state === "error" && <ErrorText error={timeline.error} />}
      {timeline.state === "ready" &&
        (timeline.data.length === 0 ? (
          <p className="muted">
            <FormattedMessage id="cow.timeline.empty" />
          </p>
        ) : (
          <ol className="timeline">
            {timeline.data.map((entry) => (
              <li key={`${entry.ref.type}:${entry.ref.id}`} className={`tl-${entry.kind}`}>
                <time dateTime={entry.ts} className="muted">
                  {dates.dateTime(entry.ts)}
                </time>
                <span className="badge">{t(`timeline.kind.${entry.kind}`)}</span>
                {entry.ref.type === "alert" && /^\d+$/.test(entry.ref.id) ? (
                  <a href={alertHref(Number(entry.ref.id))}>
                    {localized(entry.title, `timeline.kind.${entry.kind}`)}
                  </a>
                ) : (
                  <span>{localized(entry.title, `timeline.kind.${entry.kind}`)}</span>
                )}
              </li>
            ))}
          </ol>
        ))}
    </section>
  );
}

function Notes({ cowId, onChange }: { cowId: string; onChange: () => void }) {
  const t = useT();
  const intl = useIntl();
  const dates = useDates();
  const [notes, reload] = useLoad(() => api.notes(cowId), cowId);
  const [body, setBody] = useState("");
  const [category, setCategory] = useState<Schemas["NoteCategory"]>("health");
  const [pinned, setPinned] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!body.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await api.createNote(cowId, {
        body: body.trim(),
        category,
        pinned,
        agent_visible: true,
        language: intl.locale.startsWith("ar") ? "ar" : "en",
      });
      setBody("");
      setPinned(false);
      reload();
      onChange();
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError(0, "error.generic"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-labelledby="notes-title">
      <h2 id="notes-title">
        <FormattedMessage id="cow.notes.title" />
      </h2>
      <form className="form" onSubmit={submit}>
        <label>
          <FormattedMessage id="cow.notes.body" />
          {/* Notes are free text from staff: shown as text, never interpreted. */}
          <textarea
            dir="auto"
            rows={3}
            required
            value={body}
            onChange={(e) => setBody(e.target.value)}
          />
        </label>
        <div className="row">
          <label>
            <FormattedMessage id="cow.notes.category" />
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value as Schemas["NoteCategory"])}
            >
              {NOTE_CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {t(`note.category.${c}`)}
                </option>
              ))}
            </select>
          </label>
          <label className="check">
            <input type="checkbox" checked={pinned} onChange={(e) => setPinned(e.target.checked)} />
            <FormattedMessage id="cow.notes.pinned" />
          </label>
          <button type="submit" className="primary" disabled={busy}>
            <FormattedMessage id="cow.notes.add" />
          </button>
        </div>
        {error && <ErrorText error={error} />}
      </form>

      {notes.state === "loading" && <Loading />}
      {notes.state === "error" && <ErrorText error={notes.error} />}
      {notes.state === "ready" &&
        (notes.data.length === 0 ? (
          <p className="muted">
            <FormattedMessage id="cow.notes.empty" />
          </p>
        ) : (
          <ul className="notes">
            {notes.data.map((note) => (
              <li key={note.id} className={note.pinned ? "pinned" : undefined}>
                <p dir="auto" className="note-body">
                  {note.body}
                </p>
                <span className="muted">
                  {note.pinned && <FormattedMessage id="cow.notes.pinned" />}{" "}
                  {t(`note.category.${note.category}`)} ·{" "}
                  <time dateTime={note.created_at}>{dates.dateTime(note.created_at)}</time>
                </span>
              </li>
            ))}
          </ul>
        ))}
    </section>
  );
}

function Documents({ cowId, onChange }: { cowId: string; onChange: () => void }) {
  const t = useT();
  const intl = useIntl();
  const dates = useDates();
  const [docs, reload] = useLoad(() => api.documents(cowId), cowId);
  const [file, setFile] = useState<File | null>(null);
  const [category, setCategory] = useState<Schemas["DocumentCategory"]>("vet_report");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [formKey, setFormKey] = useState(0);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    if (file.size > MAX_DOCUMENT_BYTES) {
      setError(new ApiError(413, "error.document.too_large", { max_bytes: MAX_DOCUMENT_BYTES }));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api.uploadDocument(cowId, file, category);
      setFile(null);
      setFormKey((k) => k + 1); // clears the file input
      reload();
      onChange();
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError(0, "error.generic"));
    } finally {
      setBusy(false);
    }
  }

  async function download(doc: Schemas["Document"]) {
    setError(null);
    try {
      const blob = await api.downloadDocument(doc.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = doc.filename;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError(0, "error.generic"));
    }
  }

  return (
    <section className="card" aria-labelledby="docs-title">
      <h2 id="docs-title">
        <FormattedMessage id="cow.documents.title" />
      </h2>
      <form className="form" onSubmit={submit} key={formKey}>
        <div className="row">
          <label>
            <FormattedMessage id="cow.documents.file" />
            <input
              type="file"
              accept={ACCEPT}
              required
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            />
          </label>
          <label>
            <FormattedMessage id="cow.documents.category" />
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
          <button type="submit" className="primary" disabled={busy || !file}>
            <FormattedMessage id={busy ? "cow.documents.uploading" : "cow.documents.upload"} />
          </button>
        </div>
      </form>
      {error && <ErrorText error={error} />}

      {docs.state === "loading" && <Loading />}
      {docs.state === "error" && <ErrorText error={docs.error} />}
      {docs.state === "ready" &&
        (docs.data.length === 0 ? (
          <p className="muted">
            <FormattedMessage id="cow.documents.empty" />
          </p>
        ) : (
          <ul className="documents">
            {docs.data.map((doc) => (
              <li key={doc.id}>
                <button type="button" className="link" onClick={() => download(doc)}>
                  <bdi dir="auto">{doc.filename}</bdi>
                </button>
                <span className="muted">
                  {t(`document.category.${doc.category}`)} ·{" "}
                  {intl.formatNumber(doc.size_bytes / 1024, { maximumFractionDigits: 0 })}{" "}
                  <FormattedMessage id="common.kb" /> ·{" "}
                  <time dateTime={doc.uploaded_at}>{dates.dateTime(doc.uploaded_at)}</time>
                </span>
              </li>
            ))}
          </ul>
        ))}
    </section>
  );
}
