# Meeting transcripts: what a minutes flow should find

The bench's meeting transcripts (`src/visual_agent_forge/backend/services/bench_data/`)
with the tasks a right answer lists: the key for running a minutes flow,
or a chat, on them by hand. `vaf bench-flow` counts a model's list against
the same key, written as patterns in `bench_data/meeting_keys.yaml`, with a pattern for every deadline the
meeting names ([measuring models in a flow](cli.md#measuring-models-in-a-flow)). What
models found on them is on the
[model benchmarks](model_benchmarks.md#meetings-chat-or-flow) page.

| File | Words | What it tests |
|---|---|---|
| `besprechung.txt` | 775 | the build task *minutes* ([the minutes challenge](model_benchmarks.md#the-minutes-challenge)) |
| `besprechung_lang.txt` | about 3,900 | 29 tasks, six of them missing from the closing summary; a corrected date, a hand-over |
| `serie_2.txt`, `serie_3.txt` | about 1,000 and 900 | two weekly meetings after the long one: a list kept over weeks |
| `strategie_meeting.txt` | about 1,100 | another form (`[Name] (12:18):`), corrections and hand-overs |
| `crm_meeting.txt` | about 700 | a task with a condition for someone who was not there |

## The long meeting

Five people, the traps spread over the whole text. 29 tasks:

- Anna: offer to Krume (by next Friday; said three times), ask for the
  till access (tomorrow morning), fix the first meeting with Grün (by the
  end of the week), offer a maintenance contract to Studio Licht (by the
  end of November), reference list (by the fair), flyer texts (after the
  offer);
- Ben: the till system's interface, estimate for Krume (by Tuesday),
  staging (by Wednesday), backup test (**27 November**: corrected from
  the 20th, which Clara's summary says again and Ben corrects), propose
  the move date, read Emil's estimate (Monday), the security updates on
  six customer sites (this week), write access to the tickets for Emil
  (right after the meeting);
- David: book the stand (by the end of the month), send Clara its cost,
  flyer draft, the social media post when the pre-order is live, the blog
  article on Krume (by mid-December): **two tasks**, not one;
- Clara: budget (by 15 November), mail to the three customers (once the
  date is set), the lawyer checks the contract for Grün (after the first
  meeting);
- Emil: the estimate for Grün's shop (by Tuesday; **first Ben's**, handed
  to Emil), close the old tickets (by the end of the month), the Christmas
  party (**open first**, Emil takes it on near the end);
- everyone: holidays into the team calendar by Friday;
- open: the privacy policy, catering at the stand, accessibility of the
  own site.

Clara's summary leaves out six (the maintenance offer, the security
updates, write access, the post, the blog article, the old tickets): a
flow that takes the summary for the list misses them. No tasks: the SSL
certificate and the references to Grün (done), the photos (settled), the
coffee machine (ordered), a new post (undecided), time tracking and a
plugin list (next meeting), a chatbot and a customer survey (ideas).

## A series of three meetings

The long meeting is the first; two weekly *Jour fixe* meetings go through
last week's list: tasks done, dates moved, a task dropped, open tasks
someone takes on, new ones. A flow that keeps a list over weeks gets last
week's list and the new transcript.

After meeting 2 (open tasks):

- Anna: fix the kick-off with Krume (by Wednesday; new), hold the first
  meeting with Grün (Tuesday; was "fix the date"), the maintenance offer
  (by the end of November; not mentioned, still open), reference list
  (by the fair), flyer texts (after the offer);
- Ben: backup test (**4 December**, moved again), propose the move date,
  the update for Studio Licht (by Monday; five of six sites done), read
  Emil's privacy policy draft, a reminder for the till system's key
  (new);
- David: flyer draft, blog article (by mid-December);
- Clara: budget (**22 November**, moved), mail to the three customers
  (after the move date), the contract for Grün to the lawyer;
- Emil: old tickets (by the end of the month), the Christmas party
  (reserve the restaurant by Friday), the privacy policy draft (by the
  end of next week; **was open**);
- open: catering at the stand, accessibility.
- Done: the offer to Krume, the till access, the interface, the
  estimate, staging, five of six updates, write access, the estimate for
  Grün and its reading, the stand (booked, provisionally) and its cost,
  holidays. **Dropped**: the social media post (Mrs Krume declined). No
  task: a screen at the stand (an idea, waits for the budget).

After meeting 3 (open tasks):

- Anna: offer to Grün (by 5 December; new), flyer texts (**by 4
  December**), reference list (by the fair), Studio Licht's question about
  the hours (by phone);
- Ben: offers for the accessibility check (by the end of the month;
  **was open**), read the privacy policy (by Monday), build Krume's
  pre-order (by mid-December; new), the move (night of 9 to 10 December),
  the four tickets Emil passed on (next week);
- David: catering (by mid-December; **was open**), book the stand for
  good (today), blog article (**by the end of January**);
- Clara: mail to the customers (by Friday), the contract for Grün to the
  lawyer (this week);
- Emil: invitations to the Christmas party (by Friday);
- open: none.
- Done: budget, kick-off, first meeting with Grün, maintenance offer,
  backup test, update for Studio Licht, the key's reminder, flyer draft,
  old tickets, the privacy policy draft, the restaurant. **Dropped**: the
  screen at the stand. No task: a new post (not in the budget).

## A meeting of another kind

Written by Gemini in another form (`[Name] (12:18):` with times, roles,
a moderator handing out tasks, a person joining late, passages left out),
`strategie_meeting.txt`. 7 tasks:

- Michael: the SSL certificates and the firewall today (at 10); the
  production migration **next Tuesday** (moved up for his conference);
  product photos in the hall on Wednesday, in the shared folder by 2 pm
  (hesitant, then yes);
- Sarah: the discount matrix by **Monday morning** (first "tomorrow
  afternoon", corrected for a workshop); reading the landing page texts on
  **Wednesday morning** (not "this afternoon");
- David: check and adapt the data processing agreements, the draft in the
  portal by Friday noon (**Michael declines**, David takes it);
- Lisa: the landing page's final release by the end of the week.

Two small follow-ups count only for a strict reading: Michael sends
Thomas a note after the fix ("Mach ich."), Lisa fetches the raw photos.
The moderator's summary names all seven with the corrections in: this
text tests corrections and hand-overs, the long one also tasks no summary
names.

`crm_meeting.txt`, in the same form, four people. 10 tasks:

- Michael: a short technical plan for the CRM webhook and whether the
  HubSpot API limits suffice, by next Wednesday; agree on the mandatory
  fields with Sarah this afternoon; mail the three freelancers today with
  a deadline on the 15th; the steps in the internal wiki by Friday;
- Sarah: the mandatory fields as a table; **plan B for the vector
  graphics**: her working student Anna (not in the meeting) does them if
  the agency has not delivered by tomorrow morning, Sarah passes them on;
- Lisa: call the agency right after the meeting; forward the raw files to
  Sarah at once; the shift plan to everyone tonight;
- everyone: answers and changes to the shift plan into the calendar by
  Friday.

"Wer bis dahin nicht umgestellt ist, wird temporär gesperrt" is a
consequence, not a task. The summary leaves out four (the call, the raw
files, the freelancers' mail, the calendar for everyone) and names plan B.
