# Bug Time Machine

**The problem.** "Works on my machine" survives because a crash report is not a reproducer. A log line says `KeyError: 'currency'` and nothing else: not the request that carried the bad value, not what the service answered on the way there, not the environment it ran in. So someone spends an afternoon guessing, or the bug closes as "cannot reproduce". The expensive part of debugging a production crash is rebuilding the environment that produced it.

**What we built.** A capture layer that writes a **replay capsule** the moment a request crashes, and one command that replays that exact crash on a laptop.

- The capsule holds the request, every downstream call and the answer it got (in order), the environment variable names, the exception and its frames, and a report of what was scrubbed. It is one JSON file of a few KB.
- `btm replay <id>` loads the capsule, imports the handler it names, feeds it the recorded answers, and compares the exception. Same type and message means the crash is back.
- A call the capsule never saw raises a divergence instead of quietly reaching the network, so a replay can never lie about what it did.
- When the bug is fixed, the same capsule reports that it no longer crashes. The capsule doubles as a regression test nobody had to write.

**Privacy is the design constraint, not a feature bolted on.** A replay capsule is only useful if it can be shared, and it can only be shared if it holds no personal data. Two rules, in order:

1. **By key.** A field whose name says it holds identity (`name`, `email`, `phone`, `address`, `card`, `token`, `password`, `cookie`, `session`) is replaced whole, whatever it contains.
2. **By value.** Everywhere else, free text is scanned and only the personal spans are replaced, so the words that caused the bug survive.

Replacements are stable tokens derived from the value, so the same email in a body field and inside a note becomes the same token, and logic that compares two values still behaves the same in the replay. The demo greps the capsule for the name, email, phone and auth token that went in and gets zero hits, while the buggy currency value that caused the crash is still there.

**Where AWS fits.** The capture core is plain Python, so it runs anywhere. On a real service:

- **Lambda** hosts the handler with the capture wrapper.
- **CloudWatch Logs** holds one line per capsule, keyed by request id, with short retention.
- **S3** holds the larger capsules, with a pointer in the log line.
- **SAM CLI** builds and runs the function locally; **Finch** gives replay a container to run in, so the crash comes back on a machine with nothing installed.
- A **CloudWatch alarm** on function errors means a fresh crash can print its own `btm replay` command.

`btm pull <id> --log-group ...` fetches the capsule from CloudWatch (following the S3 pointer when there is one), and then replay is entirely local. The point is that the environment stops being the thing you have to reproduce: the capsule is the environment.

**What works today.** The full loop runs locally with no AWS account: a small order service, a crash on demand, a capsule written at the moment of the crash, and the same failure reproduced from the capsule alone. Fifteen tests cover the scrubber, capture, replay, the cloud pull and the container path. The AWS half is a small SAM stack: one Lambda with a Function URL, one private S3 bucket with a three-day lifecycle, a log group at three-day retention, and one alarm. No VPC, no NAT, nothing with a running clock.

**Known limits.** A personal name typed inside free text, with no email, phone, card or token beside it, is not detected: structured fields are covered, prose is best effort. Replay reproduces the handler, not the infrastructure: it proves the code path, not the network. And a capsule is only as good as the calls the handler is allowed to make through its clients.
