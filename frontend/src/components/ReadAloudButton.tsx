import type { SpokenItem } from "../lib/speechText";
import { useLanguage } from "../state/LanguageProvider";
import type { SpeechOutput } from "../state/useSpeechOutput";
import { Button } from "./Button";
import { Icon } from "./Icon";

export interface ReadAloudButtonProps {
  /** Unique id of the item on this screen (row id, customer id, reminder id, ...). */
  id: string;
  /** Text and voice Language, from `cardSpeech`, `balanceSpeech`, `draftSpeech` or `answerSpeech`. */
  item: SpokenItem;
  /** One `useSpeechOutput()` shared by every button on the screen, so a press stops the others (Requirement 6.9). */
  speech: SpeechOutput;
  className?: string;
}

/**
 * "Read aloud" for one item (Requirements 6.2, 6.3, 6.9, 6.10). Renders
 * nothing when the browser has no Speech_Output (Requirement 6.7). While the
 * item is spoken the button reads "Stop". When no voice exists for the item's
 * Language, a message with an icon says reading aloud is unavailable.
 */
export function ReadAloudButton({ id, item, speech, className = "" }: ReadAloudButtonProps) {
  const { t } = useLanguage();
  if (!speech.supported) return null;
  const speaking = speech.speakingId === id;
  const unavailable = speech.unavailableId === id;
  return (
    <div className={`flex flex-col items-start gap-1 ${className}`.trim()}>
      <Button
        icon={speaking ? "stop" : "readAloud"}
        label={t(speaking ? "action.stop" : "action.readAloud")}
        data-speaking={speaking}
        onClick={() => speech.toggle(id, item.text, item.lang)}
      />
      {unavailable && (
        <p role="status" className="flex items-start gap-2 text-sm text-paper-200">
          <Icon name="warning" size={20} />
          <span>{t(speech.unavailableKey)}</span>
        </p>
      )}
    </div>
  );
}
