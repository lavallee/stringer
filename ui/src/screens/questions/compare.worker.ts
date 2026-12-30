// Compares two versions off the main thread: a long manuscript can take a while on a phone.
import { compareText } from "@/logic/compare-text";

self.onmessage = ({ data }: MessageEvent<{ before: string; after: string }>) => {
  self.postMessage(compareText(data.before, data.after));
};
