#!/usr/bin/env python3
# translate_srt.py - SRT translation with an OpenAI-compatible chat endpoint,
# preserving cue indices and timestamps exactly.
#
# Library:  translate_cues(cues, endpoint, model, batch=20, target_lang="zh")
# CLI:      python app/translate_srt.py IN.srt OUT.srt ENDPOINT MODEL [batch] [target_lang]
import json, os, re, sys, time, urllib.request

LANG_NAMES = {"zh": "Simplified Chinese", "en": "English", "ja": "Japanese",
              "ko": "Korean", "fr": "French", "de": "German", "ru": "Russian",
              "uk": "Ukrainian", "es": "Spanish", "pt": "Portuguese",
              "it": "Italian", "ar": "Arabic", "hi": "Hindi"}


def parse_cues(text):
    cues = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = block.splitlines()
        if len(lines) >= 3 and "-->" in lines[1]:
            cues.append((lines[0].strip(), lines[1].strip(),
                         "\n".join(lines[2:]).strip()))
    return cues


def call(endpoint, model, prompt, max_tokens=2048):
    body = {"model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.7, "max_tokens": max_tokens}
    if os.environ.get("HYMT3_PARAMS", "1") == "1":
        body.update({"top_p": 0.6, "top_k": 20, "repetition_penalty": 1.05})
    payload = json.dumps(body).encode()
    req = urllib.request.Request(endpoint, data=payload,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.load(r)["choices"][0]["message"]["content"].strip()


def _prompt(block, target_lang="zh"):
    name = LANG_NAMES.get(target_lang, target_lang)
    return (f"Please accurately translate the following text into {name}.\n"
            "You must **retain the exact same number of delimiters in the translation. "
            "Strictly do not omit, escape, or translate these symbols, and pay close "
            "attention to their placement**.\n\n"
            "Keep every cue's index number and both timestamps EXACTLY as they are; "
            "translate only the subtitle text. Output only the translated SRT block, "
            "nothing else.\n\n" + block)


def translate_cues(cues, endpoint, model, batch=20, log=print, target_lang="zh"):
    result = []
    for i in range(0, len(cues), batch):
        chunk = cues[i:i + batch]
        block = "\n\n".join(f"{n}\n{ts}\n{text}" for n, ts, text in chunk)
        translated = parse_cues(call(endpoint, model, _prompt(block, target_lang)))
        if len(translated) != len(chunk):
            log(f"batch {i}: got {len(translated)} cues, expected {len(chunk)}; "
                "falling back per cue")
            translated = []
            for n, ts, text in chunk:
                one = parse_cues(call(endpoint, model,
                                      _prompt(f"{n}\n{ts}\n{text}", target_lang),
                                      max_tokens=256))
                translated.append(one[0] if one else (n, ts, text))
        # Preserve original indices/timestamps; take only the text from the model.
        for (n, ts, _), (_, _, zh) in zip(chunk, translated):
            result.append(f"{n}\n{ts}\n{zh}")
        log(f"batch {i}: {len(translated)} cues")
    return result


def main(argv):
    inp, outp, endpoint, model = argv[1:5]
    batch = int(argv[5]) if len(argv) > 5 else 20
    target_lang = argv[6] if len(argv) > 6 else os.environ.get("TARGET_LANG", "zh")
    t0 = time.time()
    cues = parse_cues(open(inp, encoding="utf-8").read())
    print(f"{len(cues)} cues from {inp}")
    result = translate_cues(cues, endpoint, model, batch=batch, target_lang=target_lang)
    open(outp, "w", encoding="utf-8", newline="\n").write("\n\n".join(result) + "\n")
    print(f"wrote {len(result)} cues -> {outp} in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main(sys.argv)