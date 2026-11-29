export type GhoLibEmojiName = "reading" | "sleeping" | "excited" | "search";

export function GhoLibMascot({
  variant = "icon",
  className = "w-8 h-8",
}: {
  variant?: "icon" | "badge";
  className?: string;
}) {
  const src = variant === "badge" ? "/app/brand/gholib-badge.png" : "/app/brand/gholib-icon.png";
  return (
    <img
      src={src}
      alt="GhoLib mascot"
      className={`${className} shrink-0 select-none object-contain drop-shadow-sm`}
      draggable={false}
    />
  );
}

export function GhoLibEmoji({
  name,
  className = "w-6 h-6",
  alt,
}: {
  name: GhoLibEmojiName;
  className?: string;
  alt?: string;
}) {
  return (
    <img
      src={`/app/brand/emoji-${name}.webp`}
      alt={alt || `GhoLib ${name}`}
      className={`${className} inline-block shrink-0 select-none object-contain`}
      draggable={false}
    />
  );
}
