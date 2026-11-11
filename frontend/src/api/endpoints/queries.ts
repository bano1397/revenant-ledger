import type { RequestOptions } from "../client";
import { apiClient } from "../registry";
import { QueryAnswer } from "../schemas";

export type AnswerLanguage = "urdu" | "roman_urdu" | "english";

export interface QueryBody {
  text: string;
  answer_language: AnswerLanguage;
  /** Set when the shopkeeper picked one of the answer's candidates. */
  customer_id?: string;
}

/** `POST /queries`: the Backend receives text only, never audio. */
export function askQuestion(body: QueryBody, opts?: RequestOptions): Promise<QueryAnswer> {
  return apiClient().send("POST", "/queries", body, QueryAnswer, opts);
}
