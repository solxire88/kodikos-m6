import alert from "../icons/moovision-icon-alert.svg?raw";
import approval from "../icons/moovision-icon-approval.svg?raw";
import cameraView from "../icons/moovision-icon-camera-view.svg?raw";
import cow from "../icons/moovision-icon-cow.svg?raw";
import health from "../icons/moovision-icon-health.svg?raw";
import herd from "../icons/moovision-icon-herd.svg?raw";
import report from "../icons/moovision-icon-report.svg?raw";

/** MooVision outline icons (24 x 24 grid, 2 px stroke), inlined so they take the text colour. */
const ICONS = { alert, approval, "camera-view": cameraView, cow, health, herd, report };

export type IconName = keyof typeof ICONS;

export function Icon({ name, size = 20 }: { name: IconName; size?: number }) {
  // The SVGs are our own bundled assets. The system draws them in one ink; swap it for currentColor.
  const svg = ICONS[name]
    .replace(/#1D4A6F/gi, "currentColor")
    .replace(/ role="img" aria-label="[^"]*"/, ' aria-hidden="true" focusable="false"')
    .replace("<svg ", `<svg width="${size}" height="${size}" `);
  return <span className="icon" aria-hidden="true" dangerouslySetInnerHTML={{ __html: svg }} />;
}
