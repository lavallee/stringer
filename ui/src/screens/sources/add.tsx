// Bring a source directly into the notebook: capture a URL or DOI, drag-and-drop a local file
// (PDF, CSV, Markdown, text, HTML), or record a pasted note/transcript. Every path goes through
// flip's `add-source` so custody, hashing and extraction stay intact.
import React, { useRef, useState } from "react";
import { BookMarked, FileUp, Globe, Plus, StickyNote } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import type { Workbench } from "@/workbench/context";
import { ActStatus, useAct } from "@/screens/overview/parts";

type Mode = "url" | "file" | "note" | "bib";

function readAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const res = String(reader.result ?? "");
      const idx = res.indexOf(",");
      resolve(idx >= 0 ? res.slice(idx + 1) : res);
    };
    reader.onerror = () => reject(new Error("Could not read that file."));
    reader.readAsDataURL(file);
  });
}

export function AddSourcePanel({ wb, initialUrl = "", initialNote = "" }: { wb: Workbench; initialUrl?: string; initialNote?: string }) {
  const [open, setOpen] = useState(Boolean(initialUrl));
  const [mode, setMode] = useState<Mode>("url");
  const [url, setUrl] = useState(initialUrl);
  const [urlNote, setUrlNote] = useState(initialNote);
  const bookmarkletHref =
    typeof window !== "undefined"
      ? `javascript:(()=>{const u=encodeURIComponent(location.href),t=encodeURIComponent(document.title||'');window.open(${JSON.stringify(`${window.location.origin}${window.location.pathname}#nb/${wb.slug}/sources?clip=`)}+u+'&title='+t,'_blank');})();`
      : "#";
  const [files, setFiles] = useState<File[]>([]);
  const [fileNote, setFileNote] = useState("");
  const [uploadProgress, setUploadProgress] = useState("");
  const [dragOver, setDragOver] = useState(false);
  const [noteTitle, setNoteTitle] = useState("");
  const [noteKind, setNoteKind] = useState("file");
  const [noteText, setNoteText] = useState("");
  const [bibText, setBibText] = useState("");
  const fileRef = useRef<HTMLInputElement | null>(null);
  const act = useAct();

  if (!open) {
    return (
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="outline" onClick={() => setOpen(true)}>
          <Plus className="mr-1.5 size-3.5" aria-hidden="true" />
          Add a source
        </Button>
        <span className="text-xs text-muted-foreground">Capture a URL, upload a PDF/CSV/doc, or paste a note.</span>
      </div>
    );
  }

  const submitUrl = (event: React.FormEvent) => {
    event.preventDefault();
    if (!url.trim()) return;
    act.run(
      "capture",
      async () => {
        await wb.live.run("source-capture", { url: url.trim(), ...(urlNote.trim() ? { note: urlNote.trim() } : {}) });
        setUrl("");
        setUrlNote("");
      },
      "Source captured with a held copy.",
    );
  };

  const submitFile = (event: React.FormEvent) => {
    event.preventDefault();
    if (!files.length) return;
    const queue = [...files];
    act.run(
      "upload",
      async () => {
        let okCount = 0;
        const failed: string[] = [];
        for (let i = 0; i < queue.length; i++) {
          const item = queue[i];
          setUploadProgress(`Uploading ${i + 1} of ${queue.length}: ${item.name}…`);
          try {
            const content_base64 = await readAsBase64(item);
            await wb.live.run("source-upload", {
              filename: item.name,
              content_base64,
              ...(fileNote.trim() ? { note: fileNote.trim() } : {}),
            });
            okCount++;
          } catch (err) {
            failed.push(`${item.name} (${err instanceof Error ? err.message : "failed"})`);
          }
        }
        setUploadProgress("");
        setFiles([]);
        setFileNote("");
        if (fileRef.current) fileRef.current.value = "";
        if (failed.length) {
          throw new Error(`Uploaded ${okCount} of ${queue.length}. Failed: ${failed.join("; ")}`);
        }
      },
      queue.length === 1 ? `Uploaded ${queue[0].name} with custody and hash.` : `Uploaded ${queue.length} files with custody and hashes.`,
    );
  };

  const submitNote = (event: React.FormEvent) => {
    event.preventDefault();
    if (!noteTitle.trim() || !noteText.trim()) return;
    act.run(
      "note",
      async () => {
        await wb.live.run("source-note", {
          title: noteTitle.trim(),
          text: noteText.trim(),
          kind: noteKind,
        });
        setNoteTitle("");
        setNoteText("");
      },
      "Recorded as a held source.",
    );
  };

  const submitBib = (event: React.FormEvent) => {
    event.preventDefault();
    if (!bibText.trim()) return;
    act.run(
      "bib",
      async () => {
        const res = (await wb.live.run("source-import-bib", { text: bibText.trim() })) as { imported?: number; skipped?: number };
        setBibText("");
        if (!res.imported) throw new Error("No entries with a URL or DOI were found.");
      },
      "Imported references into the Leads tray (capture any you want to hold).",
    );
  };

  return (
    <div className="rounded-md border p-3.5 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="How to add a source">
          {([
            ["url", "URL or DOI", Globe],
            ["file", "Upload file", FileUp],
            ["note", "Paste note", StickyNote],
            ["bib", "BibTeX / RIS", BookMarked],
          ] as const).map(([id, label, Icon]) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={mode === id}
              onClick={() => setMode(id)}
              className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs transition-colors ${mode === id ? "border-foreground bg-foreground text-background" : "border-input hover:bg-muted"}`}
            >
              <Icon className="size-3.5" aria-hidden="true" />
              {label}
            </button>
          ))}
        </div>
        <button type="button" className="text-xs text-muted-foreground underline underline-offset-2" onClick={() => setOpen(false)}>
          Close
        </button>
      </div>

      {mode === "url" && (
        <form onSubmit={submitUrl} className="space-y-2">
          <div className="grid gap-2 sm:grid-cols-[1fr_14rem]">
            <label className="grid gap-1 text-xs text-muted-foreground">
              Web address or DOI
              <Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://… or 10.1000/…" required />
            </label>
            <label className="grid gap-1 text-xs text-muted-foreground">
              Note (optional)
              <Input value={urlNote} onChange={(e) => setUrlNote(e.target.value)} placeholder="Why this matters" />
            </label>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Button type="submit" size="sm" disabled={!url.trim() || Boolean(act.busy)}>
              {act.busy === "capture" ? "Capturing…" : "Capture source"}
            </Button>
            <span className="text-[11px] text-muted-foreground">
              Browser clipper:{" "}
              <a
                href={bookmarkletHref}
                onClick={(e) => e.preventDefault()}
                title="Drag this link to your bookmarks bar to clip any webpage into this notebook"
                className="rounded border border-dashed px-1.5 py-0.5 font-medium text-foreground"
              >
                Clip to {wb.slug}
              </a>{" "}
              (drag to bookmarks bar)
            </span>
          </div>
        </form>
      )}

      {mode === "file" && (
        <form onSubmit={submitFile} className="space-y-2">
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragOver(true);
            }}
            onDragLeave={() => setDragOver(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragOver(false);
              const dropped = Array.from(e.dataTransfer.files ?? []);
              if (dropped.length) setFiles((cur) => [...cur, ...dropped]);
            }}
            className={`rounded-md border border-dashed p-4 text-center text-xs transition-colors ${dragOver ? "border-foreground bg-muted/50" : "border-input"}`}
          >
            <input
              ref={fileRef}
              type="file"
              multiple
              className="sr-only"
              id="stringer-source-upload"
              onChange={(e) => {
                const picked = Array.from(e.target.files ?? []);
                if (picked.length) setFiles((cur) => [...cur, ...picked]);
              }}
            />
            <label htmlFor="stringer-source-upload" className="cursor-pointer space-y-1 block">
              <span className="font-medium text-foreground block">
                {files.length
                  ? `${files.length} file${files.length === 1 ? "" : "s"} ready to upload (click or drop to add more)`
                  : "Drop one or more files here, or click to choose"}
              </span>
              <span className="text-muted-foreground block">PDF, Markdown, plain text, CSV, HTML, or JSON (up to 20 MB each).</span>
            </label>
          </div>
          {files.length > 0 && (
            <ul className="divide-y rounded-md border px-2.5 py-1 text-xs">
              {files.map((item, idx) => (
                <li key={`${item.name}-${idx}`} className="flex items-center justify-between gap-2 py-1">
                  <span className="truncate">
                    {item.name} <span className="text-muted-foreground">({Math.max(1, Math.round(item.size / 1024))} kB)</span>
                  </span>
                  <button
                    type="button"
                    className="text-muted-foreground hover:text-foreground underline"
                    onClick={() => setFiles((cur) => cur.filter((_, i) => i !== idx))}
                  >
                    Remove
                  </button>
                </li>
              ))}
            </ul>
          )}
          {uploadProgress && <p className="text-xs text-muted-foreground" role="status">{uploadProgress}</p>}
          <div className="flex flex-wrap items-end gap-2">
            <label className="grid flex-1 gap-1 text-xs text-muted-foreground">
              Note for this batch (optional)
              <Input value={fileNote} onChange={(e) => setFileNote(e.target.value)} placeholder="Where these files came from" />
            </label>
            <Button type="submit" size="sm" disabled={!files.length || Boolean(act.busy)}>
              {act.busy === "upload" ? "Uploading…" : files.length > 1 ? `Upload ${files.length} files` : "Upload source"}
            </Button>
          </div>
        </form>
      )}

      {mode === "note" && (
        <form onSubmit={submitNote} className="space-y-2">
          <div className="grid gap-2 sm:grid-cols-[1fr_10rem]">
            <label className="grid gap-1 text-xs text-muted-foreground">
              Title
              <Input value={noteTitle} onChange={(e) => setNoteTitle(e.target.value)} placeholder="e.g. Interview notes — budget director" required />
            </label>
            <label className="grid gap-1 text-xs text-muted-foreground">
              Kind
              <NativeSelect size="sm" value={noteKind} onChange={(e) => setNoteKind(e.target.value)}>
                <NativeSelectOption value="file">Document / excerpt</NativeSelectOption>
                <NativeSelectOption value="talk">Interview / call</NativeSelectOption>
              </NativeSelect>
            </label>
          </div>
          <label className="grid gap-1 text-xs text-muted-foreground">
            Text
            <textarea
              rows={4}
              value={noteText}
              onChange={(e) => setNoteText(e.target.value)}
              placeholder="Paste an excerpt, transcript, or field notes…"
              className="w-full resize-y rounded-md border border-input bg-transparent px-2.5 py-2 text-sm shadow-xs outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50"
              required
            />
          </label>
          <Button type="submit" size="sm" disabled={!noteTitle.trim() || !noteText.trim() || Boolean(act.busy)}>
            {act.busy === "note" ? "Saving…" : "Save as source"}
          </Button>
        </form>
      )}

      {mode === "bib" && (
        <form onSubmit={submitBib} className="space-y-2">
          <label className="grid gap-1 text-xs text-muted-foreground">
            Paste BibTeX (.bib) or RIS (.ris) entries
            <textarea
              rows={5}
              value={bibText}
              onChange={(e) => setBibText(e.target.value)}
              placeholder="@article{smith2025, title={...}, doi={10.1000/xyz}, url={https://...}}"
              className="w-full resize-y rounded-md border border-input bg-transparent px-2.5 py-2 font-mono text-xs shadow-xs outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50"
              required
            />
          </label>
          <Button type="submit" size="sm" disabled={!bibText.trim() || Boolean(act.busy)}>
            {act.busy === "bib" ? "Importing…" : "Import into Leads"}
          </Button>
        </form>
      )}

      <ActStatus error={act.error} done={act.done} />
    </div>
  );
}
