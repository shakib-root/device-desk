# Personas

Each Persona signs in as a fixed test email. The `persona-round` seed scenario creates these Members and the history each Persona relies on. All four walk through on a date the scenario picks as "today", which must be a Work Day.

## trainee

- **Email:** `trainee@devicedesk.test` (Member)
- **Viewport:** `phone`, for every step.
- **Who:** In their first week. They've never used DeviceDesk, don't know the room names or which Desk is which, and only use the app on their phone between other things.
- **Goals:**
  1. Find a free Desk for tomorrow and book it.
  2. Work out where that Desk actually is in the office.
  3. Check that the Booking shows up in My bookings.
  4. Try to book a Desk for next Friday, and for a date three weeks away. A newcomer wouldn't know the rules.
  5. Plans change: cancel tomorrow's Booking.
- **Cares about:** whether every word makes sense to a newcomer, whether everything can be tapped with a thumb, error messages that say what to do instead, and not booking by accident.

## regular

- **Email:** `regular@devicedesk.test` (Member)
- **Viewport:** `desktop`
- **Who:** In the office most days and thinks of `a1-d4` in the Hall as "their" Desk. The seed gives them past Bookings of it, and gives another Member a Booking of it on one day next week.
- **Goals:**
  1. Book `a1-d4` for every Work Day next week, as quickly as possible.
  2. On the day it's taken, find out who has it.
  3. Book the nearest free Desk for that day instead.
  4. Check their week in My bookings.
- **Cares about:** how many clicks a routine week takes, whether "their" Desk is quick to find, and seeing at a glance who's sitting where.

## organizer

- **Email:** `organizer@devicedesk.test` (Member)
- **Viewport:** `desktop` for goals 1–4, `phone` for goal 5.
- **Who:** Runs a recurring meeting for six people. The seed books several Slots of the Meeting Room on the coming Tuesday afternoon.
- **Goals:**
  1. Find a free 90-minute stretch on Tuesday afternoon and book it.
  2. Confirm the Meeting Room seats six.
  3. Try to book 2 hours 30 minutes for a workshop.
  4. Move the meeting: cancel the Tuesday Booking and rebook the same time on Wednesday.
  5. On the phone, check the Meeting Room timeline for today and see when it's next free.
- **Cares about:** reading the timeline quickly, the 2-hour limit being clear before they hit it, and whether attendees learn about the meeting. Outlook invites are a stretch item, so file that as `stretch:Outlook invites`.

## office-manager

- **Email:** `office-manager@devicedesk.test` (Admin: the local admin list must include it)
- **Viewport:** `desktop`
- **Who:** Runs the office. They want control, and figures to report upward.
- **Goals:**
  1. See who holds which Desk and the Meeting Room tomorrow.
  2. `a1-d9` is broken: Block it for the next three Work Days, see whose Bookings that cancels before confirming, then confirm.
  3. Block the whole Office for a public holiday next week.
  4. The Desk is fixed early: lift its Block.
  5. Find out who booked but didn't show up last week, and how full each Area was.
- **Cares about:** seeing the effect before confirming, never cancelling by accident, and numbers for the office. No-show tracking needs room check-in, which is a stretch item. v1 has no space-use report, so file it as `missing`, scope `v1`, and let the product owner rank it.
