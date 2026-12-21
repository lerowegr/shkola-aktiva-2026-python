import test from "node:test";
import assert from "node:assert/strict";

import { avatarTone, initialsOf } from "./avatar.ts";
import { can, canAny, canGrantRole, sanitizePermissions } from "./permissions.ts";
import { allowedScores, reviewSummary, validScore } from "./review.ts";
import { linkParts, parseHelp } from "./rich-help.ts";
import { parseFacultyFilter, facultyMatches } from "./faculty.ts";
import { stageState } from "./stages.ts";

test("аватары: тон детерминирован, инициалы из имени и ника", () => {
  assert.equal(avatarTone("user-1"), avatarTone("user-1"));
  assert.match(avatarTone("user-1"), /bg-brand-/);
  assert.equal(initialsOf("Катя Белова"), "КБ");
  assert.equal(initialsOf("@ivan_p"), "I");
  assert.equal(initialsOf(""), "?");
});

test("права: владелец может всё, неизвестное право запрещено, роль не шире своих прав", () => {
  const owner = { isOwner: true, isActive: true, permissions: [] };
  const master = { isOwner: false, isActive: true, permissions: ["applications.review"] };
  assert.equal(can(owner, "roles.manage"), true);
  assert.equal(can(master, "applications.review"), true);
  assert.equal(can(master, "roles.manage"), false);
  assert.equal(can(master, "unknown.permission"), false);
  assert.equal(can({ ...master, isActive: false }, "applications.review"), false);
  assert.equal(canAny(master, ["roles.manage", "applications.review"]), true);
  assert.equal(canGrantRole(master, ["applications.review"]), true);
  assert.equal(canGrantRole(master, ["roles.manage"]), false);
  assert.deepEqual(sanitizePermissions(["applications.review", "nope", "applications.review"]), ["applications.review"]);
});

test("оценки: итог, статус и допустимые баллы по расшифровкам", () => {
  const criteria = [{ id: "a", maxScore: 4 }, { id: "b", maxScore: 2 }];
  assert.deepEqual(reviewSummary(criteria, []), { total: null, max: 6, status: "new" });
  assert.deepEqual(reviewSummary(criteria, [{ criterionId: "a", score: 3 }]), { total: 3, max: 6, status: "progress" });
  assert.deepEqual(reviewSummary(criteria, [{ criterionId: "a", score: 3 }, { criterionId: "b", score: 2 }, { criterionId: "x", score: 9 }]), { total: 5, max: 6, status: "done" });
  const criterion = { maxScore: 4, levels: [{ score: 0, text: "нет" }, { score: 2, text: "средне" }, { score: 4, text: "да" }] };
  assert.deepEqual(allowedScores(criterion), [0, 2, 4]);
  assert.equal(validScore(criterion, 4), true);
  assert.equal(validScore(criterion, 3), false);
  assert.deepEqual(allowedScores({ maxScore: 2 }), [0, 1, 2]);
});

test("rich-help: заголовки, чат и ссылки", () => {
  const blocks = parseHelp("# Задание 1\nТекст\n[чат]\nКатя: Привет\nкак дела\n[/чат]");
  assert.equal(blocks[0]?.kind, "heading");
  const chat = blocks.find((block) => block.kind === "chat");
  assert.ok(chat && chat.kind === "chat");
  assert.equal(chat.messages[0]?.author, "Катя");
  assert.equal(chat.messages[0]?.text, "Привет\nкак дела");
  assert.deepEqual(linkParts("Смотри https://example.com/a."), [
    { text: "Смотри ", href: null },
    { text: "https://example.com/a", href: "https://example.com/a" },
    { text: ".", href: null },
  ]);
});

test("факультеты и этапы", () => {
  assert.equal(parseFacultyFilter("МЭО"), "МЭО");
  assert.equal(parseFacultyFilter("none"), "none");
  assert.equal(parseFacultyFilter("unknown"), "");
  assert.equal(facultyMatches(null, "none"), true);
  assert.equal(facultyMatches("МЭО", "СНиМК"), false);
  const now = new Date("2026-10-10T10:00:00Z");
  assert.equal(stageState({ mode: "AUTO", opensAt: new Date("2026-10-01T00:00:00Z"), closesAt: null }, now), "open");
  assert.equal(stageState({ mode: "AUTO", opensAt: new Date("2026-10-20T00:00:00Z"), closesAt: null }, now), "upcoming");
  assert.equal(stageState({ mode: "CLOSED", opensAt: null, closesAt: null }, now), "closed");
});
