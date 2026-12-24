import React, { useState } from 'react';
import { ActivityIndicator, Linking, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { Feather } from '@expo/vector-icons';
import type { StreamEvent } from './chat';
import { C } from './theme';

function host(url?: string) {
  return String(url || '').replace(/^https?:\/\/(www\.)?/, '').split('/')[0];
}

/** What the assistant is doing right now, in a few words. */
export function liveLabel(event: StreamEvent) {
  const e = event as any;
  switch (e.kind) {
    case 'tool_call': case 'search_start': return `Searching “${e.query}”`;
    case 'engine_start': case 'engine_done': case 'engine_error': return 'Querying the search engines';
    case 'results_found': return `${e.count} results: choosing sources`;
    case 'open_call': return `Opening ${e.count || ''} pages`;
    case 'page_start': case 'page_done': return `Reading ${host(e.url)}`;
    default: return null;
  }
}

const siteName = (url?: string) => host(url).replace(/\.(com|it|org|net|eu)$/, '');

/** The few steps worth saying aloud in a voice conversation. */
export function spokenLabel(event: StreamEvent, lang: string) {
  const e = event as any;
  const it = lang !== 'en';
  switch (e.kind) {
    case 'tool_call': return it ? `Un momento, cerco su internet: ${e.query}.` : `One moment, I'm searching the web for: ${e.query}.`;
    case 'source_selection': {
      const names: string[] = (e.sources || []).slice(0, 3).map((source: any) => siteName(source.url));
      if (!names.length) return null;
      return it ? `I found the results. I am reading ${names.join(', ')} and other sites.` : `I have the results. I'm reading ${names.join(', ')} and other sites.`;
    }
    case 'selection_fallback': return it ? 'Found the results, now reading the pages.' : 'I have the results, now reading the pages.';
    default: return null;
  }
}

function stepLabel(e: any): string | null {
  switch (e.kind) {
    case 'tool_call': return `Search: «${e.query}»`;
    case 'engine_done': return `${e.engine}: ${e.count} results`;
    case 'engine_error': return `${e.engine}: did not respond`;
    case 'results_found': return `${e.count} unique results`;
    case 'source_selection': return e.rationale || 'Sources chosen';
    case 'page_done': return `${e.read ? 'Read' : 'Unreadable'}: ${e.title || host(e.url)}`;
    case 'tool_error': return `Search failed: ${e.message || ''}`;
    case 'selection_fallback': case 'search_fallback': case 'note': return e.text;
    default: return null;
  }
}

const open = (url?: string) => { if (url) void Linking.openURL(url).catch(() => undefined); };

/** One line: live while working, then a collapsed summary that opens on tap. */
export function Activity({ events, live }: { events: StreamEvent[]; live: string | null }) {
  const [expanded, setExpanded] = useState(false);
  const steps = events.filter((event) => stepLabel(event));
  const sources: any[] = (events.find((event) => event.type === 'sources') as any)?.sources || [];
  if (!live && !steps.length) return null;
  const summary = `Web search · ${steps.length} steps${sources.length ? ` · ${sources.length} sources` : ''}`;
  return (
    <View>
      <Pressable onPress={() => setExpanded((value) => !value)} disabled={!steps.length} style={styles.line} accessibilityRole="button">
        {live ? <ActivityIndicator size="small" color={C.accent} /> : <Feather name="globe" size={13} color={C.muted} />}
        <Text numberOfLines={1} style={styles.lineText}>{live || summary}</Text>
        {steps.length ? <Feather name={expanded ? 'chevron-down' : 'chevron-right'} size={14} color={C.muted} /> : null}
      </Pressable>
      {expanded ? (
        <ScrollView nestedScrollEnabled style={styles.list} contentContainerStyle={styles.listContent}>
          {steps.map((event, index) => {
            const e = event as any;
            return <Pressable key={index} onPress={() => open(e.url)} disabled={!e.url}><Text style={[styles.step, e.url ? styles.link : null]}>{stepLabel(e)}</Text></Pressable>;
          })}
          {sources.length ? <Text style={styles.heading}>Sources</Text> : null}
          {sources.map((source, index) => (
            <Pressable key={`${source.url}-${index}`} onPress={() => open(source.url)}><Text style={[styles.step, styles.link]}>[{source.id}] {source.title || source.url}</Text></Pressable>
          ))}
        </ScrollView>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  line: { flexDirection: 'row', alignItems: 'center', gap: 8, minHeight: 30 },
  lineText: { flexShrink: 1, color: C.muted, fontSize: 13 },
  list: { maxHeight: 260, borderLeftWidth: 2, borderLeftColor: C.line, marginTop: 4, marginBottom: 4 },
  listContent: { paddingLeft: 10, gap: 7 },
  step: { color: C.muted, fontSize: 12, lineHeight: 17 },
  link: { color: C.link },
  heading: { color: C.text, fontSize: 12, fontWeight: '600', marginTop: 4 },
});
