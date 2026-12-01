import { Loader2 } from "lucide-react";
import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import { Link, type LinkProps } from "react-router-dom";
import { cx } from "../../lib/format";

type Variant = "primary" | "secondary" | "ghost" | "danger";
type Size = "sm" | "md" | "lg" | "asha";

const VARIANT: Record<Variant, string> = {
  primary: "bg-accent text-accentFg shadow-1 hover:brightness-[1.15] active:translate-y-px",
  secondary: "bg-surface text-text border border-borderStrong hover:border-accent hover:text-accentText",
  ghost: "text-accentText hover:bg-accentSoft",
  danger: "bg-alert text-onAlert hover:brightness-110",
};

const SIZE: Record<Size, string> = {
  // 44px on phones (thumb targets), compact 36px once there's a mouse-sized layout.
  sm: "min-h-11 md:min-h-9 px-3 text-[0.9375rem] rounded-md",
  md: "min-h-11 px-4 text-[0.9375rem] rounded-md",
  lg: "min-h-12 px-5 text-base rounded-md",
  asha: "min-h-14 px-6 text-xl w-full rounded-lg",
};

export function buttonClass(variant: Variant = "primary", size: Size = "md", extra?: string): string {
  return cx(
    "inline-flex items-center justify-center gap-2 font-semibold transition-[background-color,border-color,color,filter,transform] duration-150 disabled:opacity-55 disabled:cursor-not-allowed disabled:shadow-none",
    VARIANT[variant],
    SIZE[size],
    extra,
  );
}

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
  loading?: boolean;
  icon?: ReactNode;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "primary", size = "md", loading = false, icon, className, children, disabled, type = "button", ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={buttonClass(variant, size, className)}
      {...rest}
    >
      {loading ? <Loader2 size={16} strokeWidth={2} className="animate-spin motion-reduce:animate-none" aria-hidden="true" /> : icon}
      {children}
    </button>
  );
});

interface ButtonLinkProps extends LinkProps {
  variant?: Variant;
  size?: Size;
}

export function ButtonLink({ variant = "primary", size = "md", className, ...rest }: ButtonLinkProps) {
  return <Link className={buttonClass(variant, size, className)} {...rest} />;
}

interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  label: string;
}

/** Icon-only button. The label is required for screen readers and the tooltip. */
export const IconButton = forwardRef<HTMLButtonElement, IconButtonProps>(function IconButton(
  { label, className, children, type = "button", ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      aria-label={label}
      title={label}
      className={cx(
        "inline-flex min-h-11 min-w-11 items-center justify-center rounded-lg text-text hover:bg-sunken disabled:opacity-50",
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  );
});
