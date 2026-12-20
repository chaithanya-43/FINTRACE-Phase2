import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { createWorker, PSM } from "tesseract.js";

const model = fileURLToPath(new URL("./node_modules/@tesseract.js-data/eng/4.0.0_best_int", import.meta.url));
const images = JSON.parse(readFileSync(0, "utf8"));
const worker = await createWorker("eng", 1, { langPath: model, cacheMethod: "none" });
try {
  await worker.setParameters({ tessedit_pageseg_mode: PSM.SPARSE_TEXT });
  const pages = [];
  for (const image of images) {
    const { data } = await worker.recognize(Buffer.from(image, "base64"));
    pages.push(data.text);
  }
  process.stdout.write(JSON.stringify(pages));
} finally {
  await worker.terminate();
}
