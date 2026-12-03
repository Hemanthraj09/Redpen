import { useRef, useState } from "react";
import { Camera, FileWarning, Loader2, PenLine, Upload } from "lucide-react";

interface UploadScreenProps {
  loading: boolean;
  error: string | null;
  serverReady: boolean | null;
  onSelectFile: (file: File) => void;
}

export function UploadScreen({ loading, error, serverReady, onSelectFile }: UploadScreenProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const cameraInputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  function handleFiles(files: FileList | null) {
    const file = files?.[0];
    if (file && !loading) {
      onSelectFile(file);
    }
  }

  return (
    <section aria-labelledby="upload-heading" className="mx-auto max-w-2xl">
      <div className="mb-8">
        <p className="font-hand text-xl text-redpen">notebook check</p>
        <h2 id="upload-heading" className="mt-1 font-serif text-3xl font-medium tracking-tight text-ink sm:text-4xl">
          Find the exact line where your working slipped.
        </h2>
        <p className="mt-3 text-base text-graphite">
          Upload one photo of a single-variable equation and your handwritten attempt. Redpen reads it line by line and guides you to fix it yourself.
        </p>
      </div>

      <div
        role="region"
        aria-label="Photo upload area"
        onDragOver={(e) => {
          e.preventDefault();
          if (!loading) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          handleFiles(e.dataTransfer.files);
        }}
        className={`notebook-sheet relative rounded-xl border-2 border-dashed p-8 text-center transition-colors sm:p-10 ${
          dragging ? "border-redpen bg-[#FFF7F5]" : "border-rule"
        }`}
      >
        <input
          ref={fileInputRef}
          type="file"
          accept="image/*"
          className="sr-only"
          aria-label="Upload notebook photo"
          disabled={loading}
          onChange={(e) => {
            handleFiles(e.target.files);
            e.target.value = "";
          }}
        />
        <input
          ref={cameraInputRef}
          type="file"
          accept="image/*"
          capture="environment"
          className="sr-only"
          aria-label="Take notebook photo with camera"
          disabled={loading}
          onChange={(e) => {
            handleFiles(e.target.files);
            e.target.value = "";
          }}
        />

        {loading ? (
          <div className="py-6" role="status" aria-live="polite">
            <Loader2 className="mx-auto h-9 w-9 animate-spin text-redpen" aria-hidden="true" />
            <p className="mt-4 font-serif text-xl text-ink">Reading your handwriting…</p>
            <p className="mt-1.5 text-sm text-graphite">
              Transcribing every line verbatim so you can check it before we verify.
            </p>
          </div>
        ) : (
          <div className="py-2">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full border border-rule bg-paper text-ink">
              <PenLine className="h-5 w-5 text-redpen" aria-hidden="true" />
            </div>
            <p className="mt-4 font-serif text-xl text-ink">Drop a notebook photo here</p>
            <p className="mt-1 text-sm text-graphite">
              Plain paper, good light, dark pen, one question per page.
            </p>

            <div className="mt-6 flex flex-col justify-center gap-3 sm:flex-row">
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex items-center justify-center gap-2 rounded-lg bg-ink px-5 py-2.5 text-sm font-medium text-paper transition-opacity hover:opacity-90 focus:outline-none focus:ring-2 focus:ring-ink focus:ring-offset-2 focus:ring-offset-paper"
              >
                <Upload className="h-4 w-4" aria-hidden="true" />
                Choose photo
              </button>
              <button
                type="button"
                onClick={() => cameraInputRef.current?.click()}
                className="inline-flex items-center justify-center gap-2 rounded-lg border border-ink/25 bg-paper px-5 py-2.5 text-sm font-medium text-ink transition-colors hover:bg-rule/40 focus:outline-none focus:ring-2 focus:ring-ink focus:ring-offset-2 focus:ring-offset-paper"
              >
                <Camera className="h-4 w-4" aria-hidden="true" />
                Take photo
              </button>
            </div>
          </div>
        )}
      </div>

      {error && (
        <div
          role="alert"
          className="mt-4 flex items-start gap-3 rounded-lg border border-redpen/35 bg-[#FDF2F3] px-4 py-3 text-sm text-ink"
        >
          <FileWarning className="mt-0.5 h-4 w-4 shrink-0 text-redpen" aria-hidden="true" />
          <div>
            <p className="font-medium text-redpen">Could not read photo</p>
            <p className="mt-0.5 text-ink/90">{error}</p>
          </div>
        </div>
      )}

      {serverReady === false && !error && (
        <div
          role="status"
          className="mt-4 flex items-start gap-3 rounded-lg border border-amber-700/30 bg-amber-50 px-4 py-3 text-sm text-ink"
        >
          <FileWarning className="mt-0.5 h-4 w-4 shrink-0 text-amber-800" aria-hidden="true" />
          <p>
            Local backend is not responding yet. Start Redpen with <code className="font-mono text-xs">bash run.sh</code>.
          </p>
        </div>
      )}

      <dl className="mt-8 grid gap-4 border-t border-rule pt-6 text-sm sm:grid-cols-3">
        <div>
          <dt className="font-medium text-ink">1. Check the reading</dt>
          <dd className="mt-1 text-graphite">Fix any misread sign before maths checks run.</dd>
        </div>
        <div>
          <dt className="font-medium text-ink">2. Spot the break</dt>
          <dd className="mt-1 text-graphite">SymPy checks each line and circles the first slip.</dd>
        </div>
        <div>
          <dt className="font-medium text-ink">3. Fix it yourself</dt>
          <dd className="mt-1 text-graphite">Work through a number test and type your own repair.</dd>
        </div>
      </dl>
    </section>
  );
}
