import { describe, expect, it } from "vitest";

import { optionProblems, toExamInput, toQuestionInput, windowMinutes } from "./schemas";
import {
  clientDeadline,
  formatCountdown,
  isAnswered,
  sameDraft,
  signedMarks,
  toAnswerSave,
  toggleOption,
  wordCount,
} from "./utils";

describe("online exam utils", () => {
  it("formats the countdown", () => {
    expect(formatCountdown(0)).toBe("00:00");
    expect(formatCountdown(-5)).toBe("00:00");
    expect(formatCountdown(299)).toBe("04:59");
    expect(formatCountdown(3909)).toBe("1:05:09");
  });

  it("computes the client deadline from the server's remaining seconds", () => {
    expect(clientDeadline(90, 1_000)).toBe(91_000);
    expect(clientDeadline(-3, 1_000)).toBe(1_000);
  });

  it("toggles options like radios or checkboxes", () => {
    expect(toggleOption("single_choice", [], 1)).toEqual([1]);
    expect(toggleOption("single_choice", [1], 2)).toEqual([2]);
    expect(toggleOption("true_false", [1], 1)).toEqual([]);
    expect(toggleOption("multiple_choice", [1], 2)).toEqual([1, 2]);
    expect(toggleOption("multiple_choice", [1, 2], 1)).toEqual([2]);
  });

  it("counts words and detects answers", () => {
    expect(wordCount("  one two\nthree ")).toBe(3);
    expect(wordCount(null)).toBe(0);
    const empty = { selected_option_ids: [], answer_text: " ", attachment: null };
    expect(isAnswered("descriptive", empty)).toBe(false);
    expect(isAnswered("single_choice", { ...empty, selected_option_ids: [3] })).toBe(true);
  });

  it("builds the autosave body per question type", () => {
    const draft = { selected_option_ids: [4], answer_text: "essay", attachment: null };
    expect(toAnswerSave("single_choice", draft)).toEqual({
      selected_option_ids: [4],
      answer_text: null,
      attachment_file_id: null,
    });
    expect(toAnswerSave("descriptive", draft)).toEqual({
      selected_option_ids: [],
      answer_text: "essay",
      attachment_file_id: null,
    });
    expect(sameDraft(draft, { ...draft, selected_option_ids: [4] })).toBe(true);
    expect(sameDraft(draft, { ...draft, answer_text: "x" })).toBe(false);
  });

  it("shows signed marks", () => {
    expect(signedMarks("2.00")).toBe("+2.00");
    expect(signedMarks("-0.50")).toBe("-0.50");
    expect(signedMarks(null)).toBe("—");
  });
});

describe("question and exam form helpers", () => {
  it("reports answer-key problems for choice questions", () => {
    expect(optionProblems("single_choice", [{ text: "a", is_correct: true }])).toEqual([
      "need_two",
    ]);
    expect(
      optionProblems("single_choice", [
        { text: "a", is_correct: true },
        { text: "b", is_correct: true },
      ]),
    ).toEqual(["single_one_correct"]);
    expect(
      optionProblems("multiple_choice", [
        { text: "A", is_correct: false },
        { text: "a", is_correct: false },
      ]),
    ).toEqual(["need_one_correct", "duplicates"]);
    expect(optionProblems("descriptive", [])).toEqual([]);
  });

  it("drops fields that do not apply to the question type", () => {
    const base = {
      subject_id: 1,
      class_id: null,
      level: "low" as const,
      question_html: "<p>Q</p>",
      explanation_html: "  ",
      image_file_id: null,
      word_limit: 50,
      options: [{ text: " a ", is_correct: true }],
      true_false_answer: false,
    };
    const tf = toQuestionInput({ ...base, question_type: "true_false" });
    expect(tf.options).toEqual([]);
    expect(tf.word_limit).toBeNull();
    expect(tf.true_false_answer).toBe(false);
    expect(tf.explanation_html).toBeNull();
    const single = toQuestionInput({ ...base, question_type: "single_choice" });
    expect(single.options).toEqual([{ text: "a", is_correct: true }]);
    expect(single.true_false_answer).toBeNull();
  });

  it("converts the exam window to ISO", () => {
    const input = toExamInput({
      title: " Quiz ",
      instructions_html: "",
      starts_at: "2030-05-01T09:00",
      ends_at: "2030-05-01T10:30",
      duration_minutes: 45,
      attempts_allowed: 1,
      passing_percent: "40",
      negative_marking: false,
      shuffle_questions: true,
      shuffle_options: false,
    });
    expect(input.title).toBe("Quiz");
    expect(input.instructions_html).toBeNull();
    expect(new Date(input.starts_at).getTime()).toBe(new Date("2030-05-01T09:00").getTime());
    expect(windowMinutes("2030-05-01T09:00", "2030-05-01T10:30")).toBe(90);
  });
});
