import type {
  AnswerSave,
  OnlineExamStatus,
  PaperQuestion,
  PortalExamState,
  QuestionType,
  SavedAnswer,
  StudentResultStatus,
} from "./schemas";

type Tone = "success" | "warning" | "danger" | "info" | "neutral";

export const EXAM_STATUS_TONE: Record<OnlineExamStatus, Tone> = {
  draft: "neutral",
  scheduled: "info",
  open: "success",
  closed: "warning",
  results_published: "success",
};

export const RESULT_STATUS_TONE: Record<StudentResultStatus, Tone> = {
  not_attempted: "neutral",
  in_progress: "info",
  pending_evaluation: "warning",
  pass: "success",
  fail: "danger",
};

export const PORTAL_STATE_TONE: Record<PortalExamState, Tone> = {
  upcoming: "info",
  open: "success",
  in_progress: "warning",
  completed: "neutral",
  missed: "danger",
};

/** "1:05:09" / "04:59" countdown text for a number of seconds (never negative). */
export function formatCountdown(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const hours = Math.floor(s / 3600);
  const minutes = Math.floor((s % 3600) / 60);
  const seconds = s % 60;
  const mm = String(minutes).padStart(2, "0");
  const ss = String(seconds).padStart(2, "0");
  return hours > 0 ? `${hours}:${mm}:${ss}` : `${mm}:${ss}`;
}

/**
 * The deadline in the client clock: the server's remaining seconds counted from when the
 * paper was received (the client clock may be wrong; the server always re-checks).
 */
export function clientDeadline(remainingSeconds: number, receivedAt: number): number {
  return receivedAt + Math.max(0, remainingSeconds) * 1000;
}

/** Toggle an option: radio-like for single choice / true-false, checkbox-like otherwise. */
export function toggleOption(
  type: QuestionType,
  selected: readonly number[],
  id: number,
): number[] {
  if (type !== "multiple_choice") return selected.includes(id) && selected.length === 1 ? [] : [id];
  return selected.includes(id) ? selected.filter((s) => s !== id) : [...selected, id];
}

export function wordCount(value: string | null | undefined): number {
  const text = (value ?? "").trim();
  return text === "" ? 0 : text.split(/\s+/).length;
}

/** Local draft of one answer (what the student currently sees). */
export interface AnswerDraft {
  selected_option_ids: number[];
  answer_text: string;
  attachment: SavedAnswer["attachment"];
}

export function draftFrom(question: PaperQuestion): AnswerDraft {
  return {
    selected_option_ids: question.answer?.selected_option_ids ?? [],
    answer_text: question.answer?.answer_text ?? "",
    attachment: question.answer?.attachment ?? null,
  };
}

export function isAnswered(type: QuestionType, draft: AnswerDraft): boolean {
  if (type === "descriptive") return draft.answer_text.trim() !== "" || draft.attachment !== null;
  return draft.selected_option_ids.length > 0;
}

export function toAnswerSave(type: QuestionType, draft: AnswerDraft): AnswerSave {
  if (type === "descriptive") {
    return {
      selected_option_ids: [],
      answer_text: draft.answer_text.trim() === "" ? null : draft.answer_text,
      attachment_file_id: draft.attachment?.file_id ?? null,
    };
  }
  return {
    selected_option_ids: draft.selected_option_ids,
    answer_text: null,
    attachment_file_id: null,
  };
}

export function sameDraft(a: AnswerDraft, b: AnswerDraft): boolean {
  return (
    a.answer_text === b.answer_text &&
    (a.attachment?.file_id ?? null) === (b.attachment?.file_id ?? null) &&
    a.selected_option_ids.length === b.selected_option_ids.length &&
    a.selected_option_ids.every((id) => b.selected_option_ids.includes(id))
  );
}

/** Signed decimal string for marks ("+2.00", "-0.50", "0.00"). */
export function signedMarks(value: string | null): string {
  if (value === null) return "—";
  const n = Number(value);
  if (n > 0) return `+${value}`;
  return value;
}
