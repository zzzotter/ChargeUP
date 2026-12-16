/**
 * 本地 OCR 引擎封装（tesseract.js）。
 *
 * - worker、core（WASM）、中文语言数据全部托管在 public/tesseract，
 *   运行时不访问任何外部 CDN，符合“本地优先、图片不上传”的设计；
 * - 多张图片复用同一个 worker，依次识别；
 * - 这里只返回按行划分、并做过基础清洗的识别文本，结构化解析见 parse.ts。
 */
import Tesseract from "tesseract.js";

export type OcrLine = {
  text: string;
};

const WORKER_PATH = "/tesseract/worker.min.js";
const CORE_PATH = "/tesseract/core";
const LANG_PATH = "/tesseract/lang/";

type WorkerPromise = ReturnType<typeof Tesseract.createWorker>;

let workerPromise: WorkerPromise | null = null;
let progressHandler: ((ratio: number) => void) | null = null;

/**
 * 归一化 OCR 文本行：
 * 1. 中文模型常把每个汉字拆开，循环压缩汉字之间的空白；
 * 2. 货币符号 ¥ 常被误识别为 美 / 羊 / # / $ 等，数字前的这些符号统一还原为 ¥。
 */
function normalizeLineText(raw: string): string {
  let s = raw;

  let prev: string;
  do {
    prev = s;
    s = s.replace(/([一-鿿])\s+(?=[一-鿿])/g, "$1");
  } while (s !== prev);

  s = s.replace(/[¥￥$美羊#]\s*(?=\d)/g, "¥");
  return s.trim();
}

function getWorker(): WorkerPromise {
  if (!workerPromise) {
    workerPromise = Tesseract.createWorker("chi_sim", Tesseract.OEM.LSTM_ONLY, {
      workerPath: WORKER_PATH,
      corePath: CORE_PATH,
      langPath: LANG_PATH,
      gzip: true,
      logger: (message) => {
        if (message.status === "recognizing text" && progressHandler) {
          progressHandler(message.progress);
        }
      },
    });
  }
  return workerPromise;
}

/** 识别一张图片，返回按阅读顺序排列、清洗后的非空文本行 */
export async function recognizeImage(
  image: File,
  onProgress?: (ratio: number) => void,
): Promise<OcrLine[]> {
  progressHandler = onProgress ?? null;
  const worker = await getWorker();
  const result = await worker.recognize(image);

  const lines: OcrLine[] = [];
  for (const raw of (result.data.text ?? "").split(/\r?\n/)) {
    const text = normalizeLineText(raw);
    if (!text) continue;
    lines.push({ text });
  }
  return lines;
}

/** 释放 worker（离开页面或切换流程时调用） */
export async function terminateOcr(): Promise<void> {
  if (!workerPromise) return;
  const worker = await workerPromise;
  await worker.terminate();
  workerPromise = null;
  progressHandler = null;
}
