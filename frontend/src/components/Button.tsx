import type { ButtonHTMLAttributes } from "react";
import { Icon, type IconName } from "./Icon";

export type ButtonVariant = "primary" | "secondary" | "danger";

/**
 * Class contract (tested): every button is at least 48 x 48 px, a primary
 * action is at least 64 px high (Requirement 5.4), and the focus ring is a
 * 3 px outline with a dark halo (Requirement 5.7).
 */
export const FOCUS_RING =
  "focus-visible:outline focus-visible:outline-[3px] focus-visible:outline-offset-2 focus-visible:outline-lantern-300 focus-visible:shadow-[0_0_0_6px_#0b0a09]";

export const BUTTON_BASE =
  "inline-flex min-h-12 min-w-12 items-center justify-center gap-2 rounded-xl px-4 text-base font-semibold disabled:cursor-not-allowed disabled:opacity-60";

export const BUTTON_PRIMARY_SIZE = "min-h-16 px-6 text-lg";

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary: `bg-lantern-400 text-ink-900 hover:bg-lantern-300 ${BUTTON_PRIMARY_SIZE}`,
  secondary: "border-2 border-night-600 bg-night-800 text-paper-50 hover:bg-night-700",
  danger: "bg-blood-700 text-paper-50 hover:bg-blood-600",
};

export interface ButtonProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children"> {
  /** Every button shows an icon together with its label (Requirement 5.5). */
  icon: IconName;
  /** Visible label in the active Language; also the accessible name. */
  label: string;
  variant?: ButtonVariant;
  /** Icon-only control: the label stays as the accessible name, visually hidden. */
  iconOnly?: boolean;
  fullWidth?: boolean;
}

export function Button({
  icon,
  label,
  variant = "secondary",
  iconOnly = false,
  fullWidth = false,
  type = "button",
  className = "",
  ...rest
}: ButtonProps) {
  const classes = [BUTTON_BASE, VARIANT_CLASSES[variant], FOCUS_RING, fullWidth ? "w-full" : "", className]
    .filter((c) => c !== "")
    .join(" ");
  return (
    <button type={type} className={classes} data-variant={variant} {...rest}>
      <Icon name={icon} size={variant === "primary" ? 28 : 24} />
      <span className={iconOnly ? "sr-only" : ""}>{label}</span>
    </button>
  );
}
