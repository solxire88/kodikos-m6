import type { Schemas } from "@barn/contracts";
import { subscribeSse } from "./alertStream";

export type DetectionFrame = Schemas["DetectionFrame"];

/** Call `onFrame` with the cows the vision worker found in each processed frame of a camera. */
export const subscribeDetections = (camId: string, onFrame: (frame: DetectionFrame) => void) =>
  subscribeSse(`/cameras/${encodeURIComponent(camId)}/detections/stream`, "detections", onFrame);
