import {
  ArrowLeft,
  ArrowRight,
  Bell,
  Camera,
  Check,
  CircleAlert,
  CircleCheck,
  Clock,
  Download,
  EyeOff,
  FileText,
  Ghost,
  HandCoins,
  Info,
  Lamp,
  Languages,
  LoaderCircle,
  Lock,
  MessageCircle,
  Mic,
  Pencil,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Share2,
  Square,
  TriangleAlert,
  Undo2,
  Upload,
  Users,
  Volume2,
  WifiOff,
  X,
  ZoomIn,
  ZoomOut,
  type LucideIcon,
} from "lucide-react";

/**
 * One icon per action, the same on every screen, and no icon shared by two
 * actions (Requirement 6.1): camera = scan, check = confirm, cross = reject,
 * pencil = edit, speech bubble = ask, bell = remind, share arrow = send.
 */
export const ICONS = {
  camera: Camera,
  confirm: Check,
  reject: X,
  edit: Pencil,
  ask: MessageCircle,
  remind: Bell,
  share: Share2,
  customers: Users,
  reports: FileText,
  back: ArrowLeft,
  next: ArrowRight,
  retry: RotateCcw,
  refresh: RefreshCw,
  restore: Undo2,
  readAloud: Volume2,
  stop: Square,
  mic: Mic,
  search: Search,
  add: Plus,
  upload: Upload,
  download: Download,
  zoomIn: ZoomIn,
  zoomOut: ZoomOut,
  language: Languages,
  advance: HandCoins,
  alert: CircleAlert,
  warning: TriangleAlert,
  info: Info,
  success: CircleCheck,
  ghost: Ghost,
  lantern: Lamp,
  "wifi-off": WifiOff,
  lock: Lock,
  clock: Clock,
  loading: LoaderCircle,
  dismiss: EyeOff,
} as const satisfies Record<string, LucideIcon>;

export type IconName = keyof typeof ICONS;

/** Icons that point along the reading direction and are mirrored in RTL (Requirement 5.17). */
export const DIRECTIONAL_ICONS: ReadonlySet<IconName> = new Set<IconName>(["back", "next"]);

export interface IconProps {
  name: IconName;
  /** Accessible name in the active Language. Omit for an icon next to visible text. */
  label?: string;
  size?: number;
  className?: string;
}

export function Icon({ name, label, size = 24, className = "" }: IconProps) {
  const Glyph = ICONS[name];
  const mirror = DIRECTIONAL_ICONS.has(name) ? "rtl:-scale-x-100" : "";
  const classes = ["shrink-0", "pointer-events-none", mirror, className]
    .filter((c) => c !== "")
    .join(" ");
  if (label !== undefined && label !== "") {
    return (
      <Glyph role="img" aria-label={label} focusable="false" size={size} className={classes} data-icon={name} />
    );
  }
  return <Glyph aria-hidden="true" focusable="false" size={size} className={classes} data-icon={name} />;
}
