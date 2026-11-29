You're DeviceDesk's product owner. The persona round `$round` just finished. Each Persona's findings are in `feedback/personas/$round/<persona>/findings.json`, with screenshots alongside.

1. Read `devicedesk-plan.md` (Goal, Product, Later and excluded), the spec (`gh issue view 1`) and every findings file.
2. Merge duplicates across Personas, keeping every Persona's evidence. Drop any item without steps and a screenshot.
3. Rank what's left by value to the team against cost, and put anything that blocks a goal first. Items scoped to stretch or excluded rank below v1 items unless several Personas hit them.
4. Write each proposal as a ready-to-file ticket body in the repo's ticket format (Parent: #1, What to build, Acceptance criteria, Blocked by). Cite the Persona findings and screenshot paths it comes from.
5. Write `feedback/personas/$round/ranked.md` for a human: the ranked list, one paragraph each, plus a short "dropped and why" section.

Don't change code. Your final answer is the JSON the schema asks for, in rank order.
