# Demo video: shot list and re-cut notes

Two cuts, both 1280x720, h264, and every terminal line in both is real output captured by
`video/make_video.py`, never typed by hand:

- `video/bug-time-machine-demo.mp4`, 2:10, silent, text on screen carries the story.
- `video/bug-time-machine-demo-narrated.mp4`, 2:10, with the twelve-clip voice track. Beats were retimed
  to the narration so no line is cut off, and the audio is placed where each beat starts.

Rebuild:

```
python3 video/make_video.py                       # silent
python3 video/add_narration.py btm-vo.zip         # narrated, retimes beats to fit the audio
```

Voice: twelve clips, one per beat, male, calm, plain, generated from the script below. Two were
regenerated: clip06 said "capped" instead of "kept" with a stray "okay" in front, and clip07's ending
rose like a question. Both were re-transcribed after the fix and now match the script word for word.

Disclosure note: the tour rules say nothing about AI voice or AI media. The only AI clause is "You can
use AI coding tools. List the ones you used in your writeup." If the voice stays in, the writeup's tools
list should name it, which costs nothing and removes the question.

| # | Beat | Length | Source |
|---|------|--------|--------|
| 1 | Title: Bug Time Machine | 4s | card |
| 2 | A 500 in production, only `KeyError: 'currency'` | 4.5s | card |
| 3 | Who it is for | 4.5s | card |
| 4 | Start the service, a normal order, the crashing order | ~13s | real run |
| 5 | A capsule was written at the moment of the crash | 4s | card |
| 6 | `btm show <id>`: request, scrubbed body, 3 recorded calls, error frames | ~9s | real run |
| 7 | `btm replay <id>`: REPRODUCED, same failure, 3 of 3 calls | ~7s | real run |
| 8 | Shareable by design | 3.5s | card |
| 9 | Grep the capsule: 0 hits for the email, the buggy value still there | ~6s | real run |
| 10 | Fix the handler, replay the same capsule: no longer crashes | ~7s | real run |
| 11 | Where AWS fits | 6s | card |
| 12 | Close: repo, no AWS account needed to replay | 5s | card |

## Adding the cloud segment (only if the console comes back)

Insert between beats 9 and 10, 35-45 seconds, and re-cut to stay under 3:00:

1. `aws lambda invoke` against the deployed function with the bad order (signed, AWS_IAM URL, so no public endpoint).
2. The 500 with a capsule id, and the same `BTM_CAPSULE` line in the CloudWatch log group.
3. `btm pull <id> --log-group /aws/lambda/btm-orders --region ap-south-1`
4. `btm replay <id>` on the laptop, same REPRODUCED line.

That keeps the story: the crash happened in the cloud, and the capsule brought it home.

## Narration

Silent by design so the terminal reads clearly. If narration is added, ~200 words fits 1:23:

> A crash report tells you a request failed. It does not tell you what the request was, what the service
> answered on the way, or how to make it happen again. So the bug lives on a machine nobody can reach.
> Bug Time Machine writes a replay capsule the moment a request crashes: the request, every downstream
> call and its answer, the error, and a report of what was scrubbed. Identity fields are replaced whole,
> so the capsule can be shared. One command replays the crash on your laptop, and if a call the capsule
> never saw is attempted, replay stops instead of quietly going to the network. Fix the bug, replay the
> same capsule, and it no longer crashes, so the capsule is a regression test you did not have to write.
> On AWS it runs in Lambda, capsules land in CloudWatch Logs and S3, and SAM CLI and Finch build and
> replay it locally. Replaying needs no AWS account at all.
