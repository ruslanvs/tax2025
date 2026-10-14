#!/usr/bin/osascript -l JavaScript
// Export every message of an Apple Mail mailbox (and its sub-mailboxes) as
// raw .eml files, so email receipts can be kept next to the bank data.
//
// Mail is asked through Apple events, so this needs no Full Disk Access; the
// first run asks once to let the terminal control Mail. Mail must be open and
// the mailbox fully downloaded (otherwise Mail returns an empty source).
//
// Output: <out-dir>/<sub-mailbox>/.../YYYY-MM-DD__<subject>.eml, where the
// date is the received date, the subject is made filesystem- and Box-safe
// (path characters replaced, emoji and pictographs dropped, whitespace
// collapsed, 120 chars max) and a __2, __3 suffix separates repeats. A
// mailbox that only holds other mailboxes yields only the sub-folders.
//
// Mail can hand out the wrong body: its envelope index (subject, date) and
// its stored message files go out of sync for a mailbox, and then several
// messages return another message's source, or the right headers glued to
// another message's body. The tool therefore decodes the Subject and Date
// headers of every source it gets and compares them with Mail's record for
// that message, and checks that a multipart body opens with the boundary its
// headers declare; a mismatch stops the run and names the mailbox. The fix on the Mail side is Mailbox > Rebuild on that mailbox
// (or taking the account offline and online again), then rerun. Leave Mail
// alone while the tool runs.
//
// The tool refuses to write into a non-empty folder: export into a fresh
// folder, review, and keep it. Nothing in Mail is modified.
//
// Usage: 10-sources/tools/export_mail_mailbox.js <account> <mailbox/path> <out-dir>
//   e.g. 10-sources/tools/export_mail_mailbox.js ruslanvs@yahoo.com Expenses/2025 \
//          00-inbox/email-receipts

ObjC.import("Foundation");

function run(argv) {
  if (argv.length !== 3) {
    fail("usage: export_mail_mailbox.js <account> <mailbox/path> <out-dir>");
  }
  const [accountName, mailboxPath, outArg] = argv;
  const outDir = absolute(outArg);
  const Mail = Application("Mail");
  const fm = $.NSFileManager.defaultManager;

  const accounts = Mail.accounts();
  const account = accounts.find((a) => a.name() === accountName);
  if (!account) {
    fail(`no account "${accountName}"; accounts: ${accounts.map((a) => a.name()).join(", ")}`);
  }

  let parent = account;
  let mailbox = null;
  for (const part of mailboxPath.split("/").filter((p) => p !== "")) {
    const children = parent.mailboxes();
    mailbox = children.find((mb) => mb.name() === part); // case-sensitive on purpose
    if (!mailbox) {
      fail(`no mailbox "${part}" under "${parentName(parent)}"; children: ${children.map((mb) => mb.name()).join(", ")}`);
    }
    parent = mailbox;
  }
  if (!mailbox) fail("mailbox path is empty");

  if (fm.fileExistsAtPath(outDir)) {
    const entries = ObjC.deepUnwrap(fm.contentsOfDirectoryAtPathError(outDir, null)) || [];
    if (entries.filter((e) => !e.startsWith(".")).length > 0) {
      fail(`output folder is not empty: ${outDir}`);
    }
  }

  const lines = [];
  exportMailbox(mailbox, outDir, "", fm, lines);
  return lines.join("\n");
}

function exportMailbox(mailbox, outDir, rel, fm, lines) {
  const dir = rel === "" ? outDir : `${outDir}/${rel}`;
  const ids = mailbox.messages.id();
  if (ids.length > 0) {
    fm.createDirectoryAtPathWithIntermediateDirectoriesAttributesError(dir, true, $(), null);
    const used = new Set();
    for (const id of ids) {
      const m = mailbox.messages.byId(id);
      const subject = m.subject() || "no-subject";
      const date = m.dateReceived().toISOString().slice(0, 10);
      const messageId = m.messageId();
      const source = m.source();
      if (!source || source.length === 0) {
        fail(`empty source for "${subject}" (${date}); is the mailbox downloaded?`);
      }
      const headers = headerBlock(source);
      const problem = checkSource(headers, subject, m.dateReceived(), messageId) || checkBody(source, headers);
      if (problem) {
        fail(`${rel === "" ? mailbox.name() : rel}: "${subject}" (${date}) came back with another message's source (${problem}); rebuild the mailbox in Mail and rerun`);
      }
      const base = `${date}__${safeName(subject)}`;
      let name = `${base}.eml`;
      for (let k = 2; used.has(name); k++) name = `${base}__${k}.eml`;
      used.add(name);
      const ok = $.NSString.alloc.initWithUTF8String(source)
        .writeToFileAtomicallyEncodingError(`${dir}/${name}`, true, $.NSUTF8StringEncoding, null);
      if (!ok) fail(`could not write ${dir}/${name}`);
    }
  }
  lines.push(`${rel === "" ? mailbox.name() : rel}: ${ids.length} messages`);
  for (const child of mailbox.mailboxes()) {
    const childRel = rel === "" ? child.name() : `${rel}/${child.name()}`;
    exportMailbox(child, outDir, childRel, fm, lines);
  }
}

// Headers of the outermost message, with folded lines unfolded.
function headerBlock(source) {
  return source.split(/\r?\n\r?\n/, 1)[0].replace(/\r?\n[ \t]+/g, " ");
}

function header(headers, name) {
  const m = headers.match(new RegExp("^" + name + ":[ \\t]*(.*)$", "im"));
  return m ? m[1].trim() : "";
}

// Returns "" when the source agrees with Mail's record for the message, else
// a short description of the disagreement.
function checkSource(headers, subject, dateReceived, messageId) {
  const headerId = header(headers, "Message-ID").replace(/^<|>$/g, "");
  if (messageId && headerId && headerId !== messageId) return `Message-ID ${headerId}`;
  const headerSubject = decodeHeader(header(headers, "Subject"));
  if (safeName(headerSubject).normalize("NFC") !== safeName(subject).normalize("NFC")) {
    return `subject "${headerSubject}"`;
  }
  const sent = Date.parse(header(headers, "Date"));
  if (!isNaN(sent) && Math.abs(dateReceived.getTime() - sent) > 3 * 86400 * 1000) {
    return `date ${header(headers, "Date")}`;
  }
  return "";
}

// Headers can be right while the body is another message's (seen once, before
// a mailbox rebuild). For a multipart message the body must open with the
// boundary the Content-Type header declares. Returns "" when fine.
function checkBody(source, headers) {
  const ct = header(headers, "Content-Type");
  const b = ct.match(/boundary\s*=\s*(?:"([^"]+)"|([^\s;]+))/i);
  if (!b) return "";
  const boundary = b[1] || b[2];
  const body = source.slice(headers.length === source.length ? source.length : source.search(/\r?\n\r?\n/));
  const first = body.match(/^--([^\r\n]+)/m);
  if (!first || first[1].trim() !== boundary) {
    return `body boundary ${first ? first[1].trim() : "(none)"} vs declared ${boundary}`;
  }
  return "";
}

// RFC 2047 encoded words (=?charset?B|Q?text?=) to plain text; other text as is.
function decodeHeader(value) {
  return value
    .replace(/(=\?[^?]+\?[BbQq]\?[^?]*\?=)\s+(?==\?)/g, "$1")
    .replace(/=\?([^?]+)\?([BbQq])\?([^?]*)\?=/g, (all, charset, enc, text) => {
      const base64 = enc.toUpperCase() === "B" ? text : toBase64(quotedPrintableBytes(text));
      const cs = charset.toLowerCase().replace(/\*.*$/, "");
      const encoding = cs === "utf-8" ? $.NSUTF8StringEncoding
        : cs === "iso-8859-1" || cs === "latin1" ? $.NSISOLatin1StringEncoding
        : cs === "us-ascii" ? $.NSASCIIStringEncoding
        : cs === "windows-1252" ? $.NSWindowsCP1252StringEncoding
        : null;
      if (encoding === null) return all;
      const data = $.NSData.alloc.initWithBase64EncodedStringOptions(base64, 1);
      if (data.isNil()) return all;
      const str = $.NSString.alloc.initWithDataEncoding(data, encoding);
      return str.isNil() ? all : ObjC.unwrap(str);
    });
}

// Byte values of a Q-encoded word ("_" is a space, =XX a byte).
function quotedPrintableBytes(text) {
  const bytes = [];
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === "=" && /^[0-9A-Fa-f]{2}$/.test(text.slice(i + 1, i + 3))) {
      bytes.push(parseInt(text.slice(i + 1, i + 3), 16));
      i += 2;
    } else {
      bytes.push(c === "_" ? 0x20 : text.charCodeAt(i) & 0xff);
    }
  }
  return bytes;
}

function toBase64(bytes) {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
  let out = "";
  for (let i = 0; i < bytes.length; i += 3) {
    const n = (bytes[i] << 16) | ((bytes[i + 1] || 0) << 8) | (bytes[i + 2] || 0);
    out += alphabet[(n >> 18) & 63] + alphabet[(n >> 12) & 63]
      + (i + 1 < bytes.length ? alphabet[(n >> 6) & 63] : "=")
      + (i + 2 < bytes.length ? alphabet[n & 63] : "=");
  }
  return out;
}

// Subject as a filename stem: path characters replaced, emoji and other
// pictographs dropped (Box refuses them), whitespace collapsed, 120 chars max.
function safeName(subject) {
  return subject
    .replace(/[\/:\\*?"<>|\x00-\x1f]/g, "_")
    .replace(/[\u{10000}-\u{10FFFF}\p{So}]/gu, "")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 120)
    .trim();
}

function absolute(p) {
  if (p.startsWith("/")) return p;
  const cwd = ObjC.unwrap($.NSFileManager.defaultManager.currentDirectoryPath);
  return `${cwd}/${p}`.replace(/\/+$/, "");
}

function parentName(obj) {
  try { return obj.name(); } catch (e) { return "account"; }
}

function fail(message) {
  $.NSFileHandle.fileHandleWithStandardError.writeData(
    $.NSString.alloc.initWithUTF8String(`error: ${message}\n`).dataUsingEncoding($.NSUTF8StringEncoding));
  ObjC.import("stdlib");
  $.exit(1);
}
