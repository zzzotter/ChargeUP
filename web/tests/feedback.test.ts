import test from "node:test";
import assert from "node:assert/strict";

import { feedbackEnabled, isFeedbackDismissed } from "../lib/feedback.ts";
import type { Modules } from "../lib/api/types.ts";

const ALL_ON: Modules = { wardrobe: true, intents: true, feedback: true };

test("反馈文案：设置未读到时按开启处理", () => {
  assert.equal(feedbackEnabled(null), true);
});

test("反馈文案：modules.feedback=false 时不展示", () => {
  assert.equal(feedbackEnabled({ ...ALL_ON, feedback: false }), false);
});

test("反馈文案：只关闭 P1/P2 不影响反馈文案", () => {
  assert.equal(feedbackEnabled({ ...ALL_ON, wardrobe: false, intents: false }), true);
});

test("反馈文案：无浏览器环境时视为未关闭", () => {
  assert.equal(isFeedbackDismissed(), false);
});