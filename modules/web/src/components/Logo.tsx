import { useIntl } from "react-intl";

type Props = {
  /** Horizontal lockup (reversed, for the blue top bar) or stacked lockup (colour, for light pages). */
  variant?: "bar" | "stacked";
  className?: string;
};

/** MooVision lockup. Arabic layouts use the Arabic files, with the tile at the start (right). */
export function Logo({ variant = "bar", className }: Props) {
  const intl = useIntl();
  const file =
    variant === "bar" ? "moovision-lockup-horizontal-reversed" : "moovision-lockup-stacked-colour";
  const name = intl.locale.startsWith("ar") ? file.replace("moovision-", "moovision-ar-") : file;
  return (
    <img
      className={className}
      src={`/brand/logo/${name}.svg`}
      alt={intl.formatMessage({ id: "app.title" })}
    />
  );
}
