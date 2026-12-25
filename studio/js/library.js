// All the projects of a bucket: listed at the same time, filled as answers come. The views listen to "change".

import { Project } from "./model.js";
import { BATCH } from "./hub.js";
import { guard, select } from "./plan.js";

const now = () => Date.now() / 1000;
const errorText = (error) => error?.message ?? "Something went wrong.";

export class Library extends EventTarget {
  constructor(source) {
    super();
    this.source = source;
    this.projects = new Map();
    this.info = null;
    this.active = null; // Set of run ids, once we may ask the Jobs API
    this.jobs = [];
    this.listed = 0;
    this.state = "loading"; // loading, ready, error
  }

  changed(name = null) {
    this.dispatchEvent(new CustomEvent("change", { detail: name }));
  }

  get list() {
    return [...this.projects.values()];
  }

  async load() {
    try {
      const [info, folders] = await Promise.all([this.source.info(), this.source.folders()]);
      this.info = info;
      const names = folders.filter(({ path }) => !path.startsWith("_") && !path.startsWith("."));
      for (const { path, uploaded } of names.sort((a, b) => b.uploaded - a.uploaded)) this.projects.set(path, new Project(path, uploaded));
      this.changed();
      await Promise.all(this.list.map((project) => this.read(project)));
      this.state = "ready";
    } catch (error) {
      this.state = "error";
      this.error = error;
    }
    this.changed();
  }

  /** Lists a project and reads its records. `fresh`: into a new object, for a last look before deleting. */
  async read(project, fresh = false) {
    const target = fresh ? new Project(project.name) : project;
    try {
      const files = await this.source.files(project.name, (count) => { if (!fresh) this.listed += count; });
      target.setFiles(files);
      await Promise.all([this.records(target, "run.json", "metas", fresh), this.records(target, "bake.json", "bakes", fresh), this.records(target, "asset.json", "assets", fresh), this.records(target, "song.json", "songs", fresh)]);
      // the states that say if a run lives, which engine a film used, and what a frame cost
      await this.records(target, "state.json", "states", fresh);
      target.error = null;
      target.compute(now(), this.active);
    } catch (error) {
      if (fresh) throw error;
      target.error = errorText(error);
    }
    if (!fresh) this.changed(project.name);
    return target;
  }

  async records(project, name, table, strict) {
    const found = {};
    await Promise.all(project.records(name).map(async (file) => {
      const id = file.path.split("/")[2];
      try {
        found[id] = await this.source.json(file);
      } catch (error) {
        if (strict || error.status === 401) throw error;
        found[id] = null; // unreadable: plan.js keeps what depends on it
      }
    }));
    project[table] = found;
  }

  /** shot.json: only the page of a project needs them. */
  async details(project) {
    if (project.detailed) return;
    project.detailed = true;
    const wanted = new Set(project.versions.flatMap((run) => Object.values(run.shots)));
    await Promise.all(project.records("shot.json").filter((file) => wanted.has(file.path.split("/")[2])).map(async (file) => {
      project.shotFiles[file.path.split("/")[2]] = await this.source.json(file).catch(() => null);
    }));
    this.changed(project.name);
  }

  /** Only the reports of the runs at work, not the whole project. */
  async refreshLive(only = this.list) {
    const live = only.filter((project) => project.ready && project.live.length);
    await Promise.all(live.map(async (project) => {
      const before = project.live.length;
      await Promise.all(project.live.map(async ({ id }) => {
        const read = (name) => this.source.json({ path: `${project.name}/runs/${id}/${name}` }).catch(() => null);
        const [meta, state] = await Promise.all([read("run.json"), read("state.json")]);
        if (meta) project.metas[id] = meta;
        if (state) project.states[id] = state;
        await this.arrived(project, id).catch(() => {}); // a listing that fails comes back at the next turn
      }));
      project.compute(now(), this.active);
      if (project.live.length < before) await this.read(project); // it ended: its film is there
      else this.changed(project.name);
    }));
  }

  /** The shots that a run at work has published since the last listing. */
  async arrived(project, id) {
    const files = await this.source.files(`${project.name}/runs/${id}/out`);
    if (files.some((file) => fingerprint(project.byPath.get(file.path)) !== fingerprint(file))) project.setFiles([...new Map([...project.files, ...files].map((file) => [file.path, file])).values()]);
  }

  async readJobs(token) {
    this.jobs = await this.source.jobs(token);
    this.active = new Set(this.jobs.map((job) => job.labels?.run).filter(Boolean));
    for (const project of this.list) if (project.ready) project.compute(now(), this.active);
    this.changed();
  }

  /**
   * Deletes what the preview showed. choices: [{project, level, extras, keep, seen: Map(path -> size and hash)}].
   * For each project: list again, plan again, delete only the files that are in both, list again. A failure stops that
   * project, not the others; starting again goes on with what is left. `signal` stops between two batches.
   */
  async clean(choices, token, onProgress, signal) {
    const report = [];
    for (const { project, level, extras, keep, seen } of choices) {
      const row = { project: project.name, planned: seen.size, deleted: 0, bytes: 0, left: 0, state: "checking", error: null };
      report.push(row);
      if (signal.aborted) { row.state = "not started"; row.left = seen.size; continue; }
      onProgress(report);
      let chosen = [];
      try {
        const fresh = await this.read(project, true);
        if (fresh.analysis.refusals.length) throw new Error(fresh.analysis.refusals[0].text);
        chosen = select(fresh.analysis, level, extras, keep).filter((item) => seen.get(item.path) === fingerprint(fresh.byPath.get(item.path)));
        row.planned = chosen.length;
        row.state = "deleting";
        for (let start = 0; start < chosen.length && !signal.aborted; start += BATCH) {
          const batch = chosen.slice(start, start + BATCH);
          await this.source.remove(guard(fresh.analysis, batch.map((item) => item.path)), token);
          row.deleted += batch.length;
          row.bytes += batch.reduce((sum, item) => sum + item.size, 0);
          onProgress(report);
        }
        row.state = signal.aborted && row.deleted < chosen.length ? "stopped" : "done";
      } catch (error) {
        row.state = row.deleted ? "failed midway" : "nothing deleted";
        row.error = errorText(error);
      }
      try { // what the bucket says now, not what we believe
        await this.read(project);
        if (chosen.length && !project.error) {
          const still = chosen.filter((item) => project.byPath.has(item.path));
          row.left = still.length;
          row.deleted = chosen.length - still.length;
          row.bytes = chosen.reduce((sum, item) => sum + item.size, 0) - still.reduce((sum, item) => sum + item.size, 0);
          if (row.state === "done" && still.length) row.state = "failed midway";
        }
      } catch { /* the report keeps the count of the batches */ }
      onProgress(report);
    }
    return report;
  }
}

export const fingerprint = (file) => (file ? `${file.size}:${file.hash ?? ""}` : "");
