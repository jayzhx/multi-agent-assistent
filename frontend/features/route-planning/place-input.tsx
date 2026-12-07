"use client";

import { Input } from "../../components/form";

import { useEffect, useId, useRef, useState } from "react";
import { Check, LoaderCircle, MapPin } from "lucide-react";
import { api, errorMessage } from "../../lib/api";
import type { Place, PointInputState } from "./route-data";

export function PlaceInput({ label, value, onChange }: {
  label: string;
  value: PointInputState;
  onChange: (value: PointInputState) => void;
}) {
  const id = useId();
  const [places, setPlaces] = useState<Place[]>([]);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [searched, setSearched] = useState(false);
  const [error, setError] = useState("");
  const [active, setActive] = useState(-1);
  const [revision, setRevision] = useState(0);
  const generation = useRef(0);
  useEffect(() => {
    const current = ++generation.current;
    const controller = new AbortController();
    setPlaces([]); setError(""); setActive(-1); setSearched(false); setLoading(false);
    const query = value.query.trim();
    if (value.place || query.length < 2) return () => controller.abort();
    const timer = window.setTimeout(() => {
      setLoading(true);
      api<{ places: Place[] }>(`/route-planning/places?${new URLSearchParams({ keywords: query })}`, { signal: controller.signal })
        .then(data => {
          if (!controller.signal.aborted && generation.current === current) { setPlaces(data.places); setSearched(true); }
        })
        .catch(error => {
          if (!controller.signal.aborted && generation.current === current) setError(errorMessage(error));
        })
        .finally(() => {
          if (!controller.signal.aborted && generation.current === current) setLoading(false);
        });
    }, 400);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [value.query, value.place, revision]);
  function choose(place: Place) {
    onChange({ query: place.name, place });
    setOpen(false);
  }
  const expanded = open && !value.place && value.query.trim().length >= 2;
  return (
    <div className="route-place-field" onBlur={event => {
      if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOpen(false);
    }}>
      <label className="field" htmlFor={id}>
        {label}
        <span className="route-place-control">
          <MapPin size={17} aria-hidden="true" />
          <Input id={id} value={value.query} placeholder={`输入${label}，并选择地点`} maxLength={100}
            role="combobox" aria-autocomplete="list" aria-expanded={expanded}
            aria-controls={expanded ? `${id}-list` : undefined}
            aria-activedescendant={expanded && active >= 0 ? `${id}-option-${active}` : undefined}
            autoComplete="off" onFocus={() => setOpen(true)}
            onChange={event => { generation.current++; onChange({ query: event.target.value, place: null }); setOpen(true); setActive(-1); }}
            onKeyDown={event => {
              if (event.key === "Escape") { setOpen(false); return; }
              if (event.key === "ArrowDown" || event.key === "ArrowUp") {
                event.preventDefault(); setOpen(true);
                if (places.length) setActive(index => (index + (event.key === "ArrowDown" ? 1 : -1) + places.length) % places.length);
              }
              if (event.key === "Enter" && expanded) {
                event.preventDefault();
                if (active >= 0 && places[active]) choose(places[active]);
              }
            }} />
          {value.place && <Check className="route-place-check" size={17} aria-label="已选择地点" />}
        </span>
      </label>
      {value.place && <p className="route-place-address" title={value.place.address}>{value.place.address || value.place.city}</p>}
      {expanded && <div className="route-place-dropdown">
        {loading && <p role="status"><LoaderCircle className="spin" size={15} aria-hidden="true" />正在查找地点…</p>}
        {error && <div className="route-place-error" role="alert">{error}<button type="button" className="route-text-button" onClick={() => setRevision(value => value + 1)}>重新搜索</button></div>}
        {!loading && !error && searched && !places.length && <p role="status">未找到地点，请补充城市或完整名称。</p>}
        {!loading && !error && !searched && <p role="status">正在准备搜索…</p>}
        <div role="listbox" id={`${id}-list`} aria-label={`${label}候选地点`} aria-busy={loading}>
          {places.map((place, index) => <button key={place.id} id={`${id}-option-${index}`} role="option" aria-selected={active === index}
            className={active === index ? "is-highlighted" : ""} type="button" tabIndex={-1}
            onMouseDown={event => event.preventDefault()} onClick={() => choose(place)}>
            <MapPin size={17} aria-hidden="true" /><span><strong>{place.name}</strong><small>{[place.city, place.address].filter(Boolean).join(" · ") || "地点信息由高德提供"}</small></span>
          </button>)}
        </div>
      </div>}
    </div>
  );
}
