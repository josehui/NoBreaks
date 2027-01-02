# First game

A pack written by hand played Water Sort (F-Droid, `com.sidhant.watersort` 1.0.31) on a real phone: **10 runs in a row, 20 levels, no AI
calls.** Measured on 2027-01-02 on the OnePlus 10 Pro of the [phone check](phone-check.md), with the runner of commit `53aa95c` and pack
version 0.1.1. The pack, the logs of every run and a recording are in the private pack repo.

## The ten runs

Each run plays two levels. Times are UTC.

|Run|Start|Result|AI calls|Time|Pours|Median time per pour|
|---|---|---|---|---|---|---|
|1|02:26:29|done|0|104 s|26|3.8 s|
|2|02:28:15|done|0|114 s|28|4.0 s|
|3|02:30:11|done|0|190 s|49|3.3 s|
|4|02:33:23|done|0|168 s|43|3.4 s|
|5|02:36:14|done|0|208 s|55|3.3 s|
|6|02:39:44|done|0|185 s|50|3.3 s|
|7|02:42:51|done|0|225 s|63|3.2 s|
|8|02:46:38|done|0|361 s|83|3.6 s|
|9|02:52:43|done|0|264 s|68|3.4 s|
|10|02:57:08|done|0|342 s|85|3.8 s|

The game itself agrees with the count: it showed level 6 before the first run and level 26 after the last.

**Time per step:** median 3.5 s per pour, 95th percentile 5.1 s, slowest 8.1 s. That is the time between two pours that follow each other
in one level. A pour is two taps, and the time includes the game's animation and the runner's 2 s pause before it acts again on the same
screen. The taps themselves take about 0.07 s each.

## Runs before the row

|Start|Pack|Levels|Result|Cause|
|---|---|---|---|---|
|01:31:33|0.1.0|2 of 2|done|First run of the finished runner, from a reset game. The pack had been tuned on real boards before|
|01:32:57|0.1.0|5 of 5|done|The recorded run, from a reset game|
|02:23:17|0.1.0|0 of 2|stopped|The phone's home screen was in front, so the runner stopped without tapping. Most likely the script for the next run had pressed Home|
|02:23:31|0.1.0|0 of 2|stopped|The pack did not know the start screen of a game played before: its button says "Continue", not "Start Game". The runner tapped nothing and was stopped by hand. Pack 0.1.1 knows the screen|

No run failed after the row began.

## Adverts

None: this game has no adverts. Its own pop-up, a holiday offer, appeared in both runs from a reset game, and the pack closed it.

## Limits

- One game, one phone, levels 1 to 25. Games with adverts are not tested.
- The pack was written by hand, by an AI agent. Learning a game is M2.
- The solver only uses pours where the whole top colour fits. In a test with random boards it found no solution for 3 of 3000 with one empty
  tube and 0 of 300 with two. On such a level the run ends as `stuck`.
- The runner needed no change for this game.
