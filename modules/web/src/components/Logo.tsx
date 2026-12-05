import { useIntl } from "react-intl";

type Props = {
  /** Primary logo: reversed for the blue top bar, colour for cream and paper pages. */
  variant?: "bar" | "stacked";
  className?: string;
};

/** MooVision primary logo. Arabic layouts use the Arabic wordmark files. */
export function Logo({ variant = "bar", className }: Props) {
  const intl = useIntl();
  const tone = variant === "bar" ? "reversed" : "colour";
  const name = intl.locale.startsWith("ar")
    ? `moovision-ar-wordmark-${tone}`
    : `moovision-primary-${tone}`;
  return (
    <img
      className={className}
      src={`/brand/logo/${name}.svg`}
      alt={intl.formatMessage({ id: "app.title" })}
    />
  );
}
