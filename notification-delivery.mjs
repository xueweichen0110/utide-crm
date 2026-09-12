import fs from 'node:fs/promises';

export async function deliverQueue(queue, send, allowedUsers, now = Date.now()) {
  const active = `${queue}.active`;
  const save = async items => {
    await fs.writeFile(`${active}.tmp`, JSON.stringify(items), 'utf8');
    await fs.rename(`${active}.tmp`, active);
  };
  let items;
  try {
    items = JSON.parse(await fs.readFile(active, 'utf8'));
    await fs.unlink(`${queue}.claimed`).catch(e => { if (e.code !== 'ENOENT') throw e; });
  }
  catch (e) {
    if (e.code !== 'ENOENT') throw e;
    // Claim raw input separately so a crash cannot lose the queued notifications.
    const claimed = `${queue}.claimed`;
    try { await fs.access(claimed); }
    catch {
      try { await fs.rename(queue, claimed); }
      catch (error) { if (error.code === 'ENOENT') return; throw error; }
    }
    items = (await fs.readFile(claimed, 'utf8')).split('\n').filter(Boolean).map(JSON.parse);
    await save(items);
    await fs.unlink(claimed);
  }
  const allowed = new Set(await allowedUsers()); // Revalidate revoked users; fail closed.
  for (const item of items) {
    item.recipients = [...new Set(item.recipients || [])].filter(u => allowed.has(u));
    // Apply at delivery too, including legacy errors queued before this policy.
    const technicalError = item.kind === 'technical_error'
      || /监控失败|UndefinedTable|Traceback|OperationalError/.test(item.message || '');
    if (technicalError) item.recipients = item.recipients.filter(u => u === 'cxw');
    if (item.inflight) {
      // A crash/timeout may have delivered the message. Do not auto-send it again.
      item.uncertain = [...(item.uncertain || []), item.inflight];
      item.recipients = item.recipients.filter(u => u !== item.inflight);
      delete item.inflight;
    }
    await save(items);
    if ((item.retryAt || 0) > now) return;
    while (item.recipients.length) {
      const userid = item.recipients[0];
      item.inflight = userid;
      await save(items);
      try {
        await send(userid, item.message);
      } catch (error) {
        delete item.inflight;
        item.attempts = (item.attempts || 0) + 1;
        if (error?.errcode === 846607 && item.attempts < 6) {
          item.retryAt = now + Math.min(60 * 60_000, 60_000 * 2 ** (item.attempts - 1));
          await save(items);
          return;
        }
        // Other failures may be ambiguous or permanent: quarantine for review.
        item.uncertain = [...(item.uncertain || []), userid];
        item.recipients.shift();
        await save(items);
        continue;
      }
      item.recipients.shift();
      delete item.inflight;
      item.attempts = 0;
      item.retryAt = now + 5000;
      await save(items); // Persist each acknowledgement before another send.
      return; // At most one successful delivery per polling interval.
    }
  }
  // Keep a recoverable audit copy, including uncertain deliveries.
  await fs.rename(active, `${queue}.completed-${now}.json`);
}
