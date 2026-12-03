# 0003 Table screen layout, turns and rating
Status: proposed
Date: 2026-12-03

## Context
0002 (*Stage 2: the table screen as a web app, with phones as remotes*) decides how stage 2 is built. It leaves
open what the screen looks like during a game, and it ranks the leaderboard by win rate with the period still to
be chosen. We went through mockups of the screen and the remote on 3 December and settled the questions below.

What shapes the answers:

- The screen is 1920 x 1080 and is read from across the table, so names and scores must be large.
- The overhead picture shows a 2:1 table. The stroke camera is a phone filming upright (9:16).
- Win rate favours whoever plays weaker opponents, and it needs a period (week, month, all time) to mean
  anything.
- The score is kept by taps on a phone. Anything the app can learn without an extra tap is welcome; anything that
  needs a tap after every shot will not get one.

## Decision
1. **Layout during a game.** The geometry gives three regions (sizes at 1920 x 1080; the CSS uses `vh` and `vw`
   as `screen.css` does today, so any monitor works):
   - **Overhead table**, top left, two thirds of the width: 1280 x 640.
   - **Stroke camera**, the right column, full height. An upright picture at 1080 high is 607 wide, so it fits.
   - **Score strip** under the table, the 1280 x 440 the table cannot use. Per player: the name (at least 5 vh),
     the ball group and the balls potted, drawn as balls (points and the current break in snooker), fouls, and the
     current run. In the middle: the game, the race and the frame score, and the frame clock. Along the bottom:
     the last tap (what *Undo* would take back) and a small QR code for the remote. A green edge marks the player
     at the table.

   The stroke camera stays in the right column for the whole game. We look at this again after testing at the
   table.
2. **Replay of every shot**, as in 0002 point 6. During a replay both camera pictures get the amber replay frame
   and label (the replay colour used today), the live table moves to a small inset at the top right (the bottom is
   taken by the score), and a bar shows the position, speed and time. The score strip stays.
3. **Idle screen.** The live table top left; under it a large QR code (*Table's free, scan to play*) and the last
   result; the leaderboard in the right column. Later ideas such as a queue or saved clips go in that column too.
4. **Game over**, shown for about 20 seconds before the idle screen: the winner, the frame score and how long it
   took, ball difference, fouls, the rating change, and the head-to-head record of the two players. *Rematch* is
   on the remote.
5. **Frames.** A game is a race to N frames (1 by default, chosen at *Start game*). *Frame to <player>* on the
   remote ends a frame and *End game* ends the race. Each frame is saved with its winner. This adds frames to the
   data in 0002 point 5; the rating below counts frames.
6. **Turns.** The app keeps track of who is at the table, without a tap per shot:
   - The player who breaks is chosen at *Start game*.
   - Every detected shot (0002 point 6) belongs to the player at the table when it starts. Its taps are the ones
     made until the next shot starts.
   - When the next shot starts, the turn stays if the previous shot got a *Potted* and no *Foul*, and passes to
     the opponent otherwise.
   - *Swap turn* on the remote fixes a missed or extra detection. Like every command, it carries a command id and
     a state version (0002 point 4).

   Each shot is saved (game, frame, number, player, start and end time, potted, foul). That gives pot rate (pots
   per shot), best run (pots in one visit) and shots per frame. These stats are only as good as shot detection, so
   they appear on the game-over screen first and go on the leaderboard once detection works reliably at the table.
7. **Rating instead of win rate** at the top of the leaderboard. This changes 0002 point 7. It is Elo:

   ```
   expected = 1 / (1 + 10 ^ ((opponent - you) / 400))
   change   = K * (result - expected)        result: 1 for a win, 0 for a loss
   ```

   - Everyone starts at 1200. K is 32 for a player's first 10 frames, then 20. Until 10 frames the leaderboard
     marks the player as new.
   - **Every frame counts**, not the whole match, so a 3-2 race moves the ratings less than a 3-0 and races of
     different lengths compare fairly.
   - **Only the result counts.** Ball difference and fouls stay as their own columns.
   - **One rating per game**: 8-ball, 9-ball and snooker. The leaderboard opens on 8-ball.
   - **Computed from the saved frames, never stored.** The app replays every frame in the order they ended and
     keeps the result in memory until a frame is added or changed. *Undo*, a corrected result or a different K
     just give new numbers. A few thousand frames take milliseconds.
   - **No period and no decay.** The rating covers all frames. *This week* shows the change since Monday 00:00,
     local time.
   - The leaderboard columns: rating, change this week, frames played, win rate, ball difference, fouls per game.

   What a frame between two settled players (K = 20) does:

   | Rating gap | Favourite expected to win | Favourite wins | Underdog wins |
   |---|---|---|---|
   | 0 | 50% | +10 | +10 |
   | 100 | 64% | +7 | +13 |
   | 200 | 76% | +5 | +15 |
   | 400 | 91% | +2 | +18 |

   The loser loses what the winner gains. A handicap suggestion can later use the same expected score.
8. **Sound is off by default.** A switch on the remote turns on a short chime when a replay starts. The double hit
   alarm (#18) would use the same speaker.

## Alternatives considered
- **Score bar across the top.** The same space is free either way. Under the table keeps the top of the picture
  for the LIVE and REPLAY labels and the live inset.
- **Stroke camera only during replays**, with the leaderboard in the column the rest of the time. The layout would
  jump between shots. Kept as an option for after testing at the table.
- **Replay only after a pot or a foul.** Fewer replays, but misses teach the most, and it would wait for a tap.
- **Win rate as the headline.** Rewards playing weaker players and needs a period. Kept as a column.
- **Rating per match instead of per frame.** Races of different lengths would count the same, and there would be
  fewer results to learn from.
- **Ball difference in the rating** (margin of victory). Works differently in each game and is harder to explain.
  It stays a column of its own.
- **Glicko or TrueSkill.** They track how sure the rating is, which helps with players who rarely play, but they are
  harder to explain and to test. Elo with a higher K for new players is enough for an office of players who meet
  often. Because ratings are computed from saved frames, switching later loses nothing.
- **One rating for all games.** 8-ball and snooker are different skills.
- **Only *Potted* and *Foul*, no turns.** No pot rate or runs.
- **A *Miss* or *End turn* button.** One more tap after nearly every shot; it would not get pressed.
- **Sound on by default.** It is an open-plan office.

## Consequences
- The score PR (0002 step 4) grows: frames, turns and the shots table, *Frame to <player>* and *Swap turn* on the
  remote, and tests for the turn rules (a pot keeps the turn, a foul or no pot passes it, a tap made before the
  next shot counts for the previous one, *Swap turn* from an out-of-date view is refused).
- The leaderboard PR (0002 step 5) computes the ratings, with tests built from the table above (two new players,
  an upset, the switch from K = 32 to 20, a corrected frame changing later ratings).
- 0002's open question on the leaderboard period is answered: there is none, the weekly change covers it. Replay
  speed stays open.
- Turn stats depend on shot detection being tuned at the table; until then they show only on the game-over screen.
- The layout is checked by hand at the table and may change, the stroke camera column first.
