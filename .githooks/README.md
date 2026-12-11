# Commit-time secret check

From the root of a newly initialized Git repository, enable the hook:

```sh
git config --local core.hooksPath .githooks
```

The hook checks staged filenames and text and reports the file, line, and rule
without printing a credential value. It requires Python 3 on PATH. Keep
credentials outside version control and review any binary or archive separately.
