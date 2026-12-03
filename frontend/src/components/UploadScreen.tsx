import { useEffect, useRef, useState } from "react";
import { ArrowRight, Camera, FileWarning, Loader2, PenLine, RotateCcw, RotateCw, Upload } from "lucide-react";

interface UploadScreenProps {
  loading: boolean;
  error: string | null;
  serverReady: boolean | null;
  onSelectFile: (file: File) => void;
}

const MAX_ROTATED_DIM = 1600;

/** Rotate an image file clockwise by 90/180/270 degrees using an offscreen canvas. */
async function rotateImageFile(file: File, degrees: number): Promise<File> {
  const deg = ((degrees % 360) + 360) % 360;
  if (deg === 0) return file;

  const srcUrl = URL.createObjectURL(file);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = () => reject(new Error("Could not decode image for rotation."));
      el.src = srcUrl;
    });

    // Cap dimensions to match backend transcription limit so mobile photos rotate quickly.
    const scale = Math.min(1, MAX_ROTATED_DIM / Math.max(img.naturalWidth, img.naturalHeight));
    const w = Math.max(1, Math.round(img.naturalWidth * scale));
    const h = Math.max(1, Math.round(img.naturalHeight * scale));
    const swap = deg === 90 || deg === 270;

    const canvas = document.createElement("canvas");
    canvas.width = swap ? h : w;
    canvas.height = swap ? w : h;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("Canvas context unavailable.");

    ctx.translate(canvas.width / 2, canvas.height / 2);
    ctx.rotate((deg * Math.PI) / 180);
    ctx.drawImage(img, -w / 2, -h / 2, w, h);

    const blob = await new Promise<Blob>((resolve, reject) => {
      canvas.toBlob(
        (b) => (b ? resolve(b) : reject(new Error("Could not export rotated photo."))),
        "image/jpeg",
        0.92
      );
    });
    const baseName = file.name.replace(/\.[^.]+$/, "") || "notebook";
    return new File([blob], `${baseName}.jpg`, { type: "image/jpeg" });
  } finally {
    URL.revokeObjectURL(srcUrl);
  }
}

export function UploadScreen({ loading, error, serverReady, onSelectFile }: UploadScreenProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const cameraInputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [sourceFile, setSourceFile] = useState<File | null>(null);
  const [readyFile, setReadyFile] = useState<File | null>(null);
  const [rotation, setRotation] = useState(0);
  const [rotating, setRotating] = useState(false);
  const [rotateError, setRotateError] = useState<string | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);

  useEffect(() => {
    if (!readyFile) {
      setPreviewUrl(null);
      return;
    }
    const url = URL.createObjectURL(readyFile);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [readyFile]);

  function handleFiles(files: FileList | null) {
    const file = files?.[0];
    if (file && !loading) {
      setSourceFile(file);
      setReadyFile(file);
      setRotation(0);
      setRotateError(null);
    }
  }

  async function handleRotate(delta: number) {
    if (!sourceFile || loading || rotating) return;
    const nextDeg = (((rotation + delta) % 360) + 360) % 360;
    setRotating(true);
    setRotateError(null);
    try {
      const rotated = await rotateImageFile(sourceFile, nextDeg);
      setRotation(nextDeg);
      setReadyFile(rotated);
    } catch {
      setRotateError("Could not rotate that image. Try uploading it upright directly.");
    } finally {
      setRotating(false);
    }
  }

  function handleRead() {
    if (readyFile && !loading && !rotating) {
      onSelectFile(readyFile);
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
          Upload one photo of a single-variable equation or expression and your handwritten attempt. Redpen reads it line by line and guides you to fix it yourself.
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
        className={`notebook-sheet relative rounded-xl border-2 border-dashed p-6 text-center transition-colors sm:p-8 ${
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
        ) : previewUrl ? (
          <div className="py-1">
            <p className="text-xs font-medium uppercase tracking-wider text-graphite">
              Make sure your writing is upright before reading
            </p>
            <img
              src={previewUrl}
              alt="Selected notebook photo preview"
              className="mx-auto mt-3 max-h-[420px] w-full rounded-lg border border-rule bg-paper object-contain"
            />
            <div className="mt-5 flex flex-wrap items-center justify-center gap-2.5">
              <button
                type="button"
                onClick={() => void handleRotate(-90)}
                disabled={rotating}
                className="inline-flex items-center gap-1.5 rounded-lg border border-rule bg-paper px-3.5 py-2 text-sm font-medium text-ink transition-colors hover:bg-rule/40 disabled:opacity-50 focus:outline-none focus:ring-2 focus:ring-ink"
              >
                <RotateCcw className="h-4 w-4" aria-hidden="true" />
                Rotate left
              </button>
              <button
                type="button"
                onClick={() => void handleRotate(90)}
                disabled={rotating}
                className="inline-flex items-center gap-1.5 rounded-lg border border-rule bg-paper px-3.5 py-2 text-sm font-medium text-ink transition-colors hover:bg-rule/40 disabled:opacity-50 focus:outline-none focus:ring-2 focus:ring-ink"
              >
                <RotateCw className="h-4 w-4" aria-hidden="true" />
                Rotate right
              </button>
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                disabled={rotating}
                className="inline-flex items-center gap-1.5 rounded-lg border border-rule bg-paper px-3.5 py-2 text-sm text-graphite transition-colors hover:bg-rule/40 hover:text-ink disabled:opacity-50 focus:outline-none focus:ring-2 focus:ring-ink"
              >
                Change photo
              </button>
            </div>
            <div className="mt-4">
              <button
                type="button"
                onClick={handleRead}
                disabled={rotating}
                className="inline-flex items-center justify-center gap-2 rounded-lg bg-ink px-6 py-2.5 text-sm font-medium text-paper transition-opacity hover:opacity-90 disabled:opacity-50 focus:outline-none focus:ring-2 focus:ring-ink focus:ring-offset-2 focus:ring-offset-paper"
              >
                {rotating ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                    Rotating…
                  </>
                ) : (
                  <>
                    Read my working
                    <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  </>
                )}
              </button>
            </div>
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

      {(error || rotateError) && (
        <div
          role="alert"
          className="mt-4 flex items-start gap-3 rounded-lg border border-redpen/35 bg-[#FDF2F3] px-4 py-3 text-sm text-ink"
        >
          <FileWarning className="mt-0.5 h-4 w-4 shrink-0 text-redpen" aria-hidden="true" />
          <div>
            <p className="font-medium text-redpen">Could not read photo</p>
            <p className="mt-0.5 text-ink/90">{error ?? rotateError}</p>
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
