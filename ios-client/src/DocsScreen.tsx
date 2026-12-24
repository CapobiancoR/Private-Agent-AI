import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Alert, KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Feather } from '@expo/vector-icons';
import * as DocumentPicker from 'expo-document-picker';
import { File } from 'expo-file-system';
import { rag, type Bot, type Doc, type RagState } from './rag';
import { C } from './theme';

const MAX_BYTES = 40_000_000;

/** Knowledge bases on the PC (Docling + txtai): each one is a specialized bot you can query from the chat. */
export function DocsScreen({ server, onClose, onAsk }: { server: string; onClose: () => void; onAsk: (bot: Bot) => void }) {
  const insets = useSafeAreaInsets();
  const [state, setState] = useState<RagState | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState('');
  const [open, setOpen] = useState<string | null>(null);
  const [docs, setDocs] = useState<Doc[]>([]);
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [name, setName] = useState('');
  const [profile, setProfile] = useState('general');
  const [purpose, setPurpose] = useState('');
  const [instructions, setInstructions] = useState('');
  const openRef = useRef<string | null>(null);
  openRef.current = open;

  const call = useCallback(async (body: object) => {
    try {
      const next = await rag(server, { ...body, kb: (body as { kb?: string }).kb ?? openRef.current ?? undefined });
      setState(next); setDocs(next.documents || []); setError(next.error || '');
      return next;
    } catch (problem) { setError(problem instanceof Error ? problem.message : 'Connection error.'); return null; }
  }, [server]);

  useEffect(() => { void call({ action: 'list' }); }, [call]);
  // While the PC analyzes the documents the list refreshes by itself.
  const analysing = !!state?.kbs.some((kb) => kb.running > 0) || docs.some((doc) => doc.run === 'RUNNING' || doc.run === 'UNSTART');
  useEffect(() => {
    if (!analysing) return;
    const timer = setInterval(() => { void call({ action: 'list' }); }, 4000);
    return () => clearInterval(timer);
  }, [analysing, call]);

  const run = async (label: string, body: object) => { setBusy(label); const result = await call(body); setBusy(''); return result; };

  const create = async () => {
    const result = await run('Creo la knowledge base…', { action: 'create', name, profile, purpose, instructions });
    if (result && !result.error) { setName(''); setPurpose(''); setInstructions(''); setCreating(false); }
  };

  const upload = async (bot: Bot) => {
    const picked = await DocumentPicker.getDocumentAsync({ multiple: true, copyToCacheDirectory: true });
    if (picked.canceled) return;
    for (const asset of picked.assets) {
      if ((asset.size || 0) > MAX_BYTES) { setError(`${asset.name}: supera 40 MB.`); continue; }
      setBusy(`Uploading ${asset.name}…`);
      try {
        const data = await new File(asset.uri).base64();
        const next = await rag(server, { action: 'upload', id: bot.id, name: asset.name, data, kb: bot.id });
        setState(next); setDocs(next.documents || []); setError('');
      } catch (problem) { setError(`${asset.name}: ${problem instanceof Error ? problem.message : 'upload failed.'}`); break; }
    }
    setBusy('');
  };

  const toggle = async (bot: Bot) => {
    if (open === bot.id) { setOpen(null); setDocs([]); return; }
    setOpen(bot.id); openRef.current = bot.id;
    await call({ action: 'list', kb: bot.id });
  };

  const confirm = (title: string, onYes: () => void) => Alert.alert(title, undefined, [{ text: 'Cancel', style: 'cancel' }, { text: 'Delete', style: 'destructive', onPress: onYes }]);
  const kbs = state?.kbs || [];
  const typeName = (id: string) => state?.profiles.find((item) => item.id === id)?.name || id;

  const newForm = state ? (
    <>
    <Text style={styles.section}>New knowledge base</Text>
    <View style={styles.card}>
      <TextInput value={name} onChangeText={setName} placeholder="Name (for example Contracts)" placeholderTextColor={C.dim} style={styles.field} maxLength={100} />
      <View style={styles.chips}>
        {state.profiles.map((item) => (
          <Pressable key={item.id} onPress={() => setProfile(item.id)} style={[styles.chip, profile === item.id && styles.chipOn]}><Text style={[styles.chipText, profile === item.id && styles.chipTextOn]}>{item.name}</Text></Pressable>
        ))}
      </View>
      <Text style={styles.note}>{state.profiles.find((item) => item.id === profile)?.when}</Text>
      <TextInput value={purpose} onChangeText={setPurpose} placeholder="What it contains (optional, helps the chat pick it)" placeholderTextColor={C.dim} style={styles.field} maxLength={300} />
      <TextInput value={instructions} onChangeText={setInstructions} placeholder="Bot instructions (optional)" placeholderTextColor={C.dim} multiline style={[styles.field, styles.multi]} maxLength={1000} />
      <Pressable onPress={() => void create()} disabled={!name.trim()} style={[styles.primary, !name.trim() && styles.disabled]}><Text style={styles.primaryText}>Create</Text></Pressable>
    </View>
    </>
  ) : null;

  return (
    <Modal visible animationType="slide" onRequestClose={onClose}>
      <KeyboardAvoidingView style={styles.screen} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <View style={[styles.header, { paddingTop: insets.top + 6 }]}>
          <Pressable onPress={onClose} hitSlop={10} accessibilityLabel="Close"><Feather name="x" size={22} color={C.text} /></Pressable>
          <Text style={styles.title}>Documents and bots</Text>
          {busy ? <ActivityIndicator size="small" color={C.accent} /> : null}
          {state?.online ? <Pressable onPress={() => setCreating((value) => !value)} hitSlop={10} accessibilityLabel="Create knowledge base"><Feather name={creating ? 'x' : 'plus'} size={24} color={C.accent} /></Pressable> : null}
        </View>
        <ScrollView contentContainerStyle={[styles.body, { paddingBottom: insets.bottom + 30 }]} keyboardShouldPersistTaps="handled">
          <Text style={styles.note}>Every knowledge base is a bot specialized in its own documents. They stay on your PC even if you close the app. The regular chat consults them on its own when needed.</Text>
          {busy ? <Text style={styles.note}>{busy}</Text> : null}
          {error ? <Text style={styles.error}>{error}</Text> : null}

          {state?.online ? <>
            {!creating ? <Pressable onPress={() => setCreating(true)} style={styles.primary}><Text style={styles.primaryText}>+ Create knowledge base</Text></Pressable> : null}
            {creating ? newForm : null}
            <Text style={styles.section}>Your bots</Text>
            {!kbs.length ? <Text style={styles.note}>No knowledge bases yet: create one with the + button.</Text> : null}
            {kbs.map((bot) => (
              <View key={bot.id} style={styles.card}>
                <View style={styles.cardHead}>
                  <View style={styles.cardText}>
                    <Text style={styles.cardTitle}>{bot.name}</Text>
                    <Text style={styles.meta}>{typeName(bot.profile)} · {bot.documents} documents · {bot.chunks} passages{bot.running ? ' · analysis running…' : ''}{bot.failed ? ` · ${bot.failed} failed` : ''}</Text>
                    {bot.purpose ? <Text style={styles.note}>{bot.purpose}</Text> : null}
                  </View>
                </View>
                <View style={styles.actions}>
                  <Pressable onPress={() => onAsk(bot)} disabled={!bot.chunks} style={[styles.primary, !bot.chunks && styles.disabled]}><Text style={styles.primaryText}>{bot.chunks ? 'Ask the bot' : 'Add files to use it'}</Text></Pressable>
                  <Pressable onPress={() => void upload(bot)} style={styles.plain}><Feather name="upload" size={15} color={C.text} /><Text style={styles.plainText}>File</Text></Pressable>
                  <Pressable onPress={() => void toggle(bot)} style={styles.plain}><Text style={styles.plainText}>Documents</Text></Pressable>
                  <Pressable onPress={() => { setEditing(editing === bot.id ? null : bot.id); setPurpose(bot.purpose); setInstructions(bot.instructions); }} style={styles.plain}><Feather name="edit-2" size={15} color={C.text} /></Pressable>
                  <Pressable onPress={() => confirm(`Delete “${bot.name}” and all its documents?`, () => void run('Elimino…', { action: 'delete', id: bot.id }))} style={styles.plain}><Feather name="trash-2" size={15} color={C.fail} /></Pressable>
                </View>
                {editing === bot.id ? (
                  <View style={styles.form}>
                    <TextInput value={purpose} onChangeText={setPurpose} placeholder="What it contains (helps the chat pick it)" placeholderTextColor={C.dim} style={styles.field} />
                    <TextInput value={instructions} onChangeText={setInstructions} placeholder="Bot instructions (tone, format, what to avoid)" placeholderTextColor={C.dim} multiline style={[styles.field, styles.multi]} />
                    <Pressable onPress={() => { void run('Saving…', { action: 'update', id: bot.id, purpose, instructions }).then(() => setEditing(null)); }} style={styles.primary}><Text style={styles.primaryText}>Save</Text></Pressable>
                  </View>
                ) : null}
                {open === bot.id ? (
                  <View style={styles.form}>
                    {!docs.length ? <Text style={styles.note}>No documents.</Text> : null}
                    {docs.map((doc) => (
                      <View key={doc.id} style={styles.docRow}>
                        <View style={styles.cardText}>
                          <Text numberOfLines={1} style={styles.docName}>{doc.name}</Text>
                          <Text style={styles.meta}>{doc.run === 'DONE' ? `${doc.chunks} passages` : doc.run === 'FAIL' ? `failed · ${doc.message}` : `analisi ${Math.round((doc.progress || 0) * 100)}%`}</Text>
                        </View>
                        <Pressable onPress={() => confirm(`Remove “${doc.name}”?`, () => void run('Rimuovo…', { action: 'delete_document', id: bot.id, document: doc.id, kb: bot.id }))} hitSlop={8}><Feather name="trash-2" size={15} color={C.dim} /></Pressable>
                      </View>
                    ))}
                  </View>
                ) : null}
              </View>
            ))}

          </> : null}
        </ScrollView>
      </KeyboardAvoidingView>
    </Modal>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: C.bg },
  header: { flexDirection: 'row', alignItems: 'center', gap: 14, paddingHorizontal: 16, paddingBottom: 12, backgroundColor: C.header },
  title: { flex: 1, color: C.text, fontSize: 17, fontWeight: '700' },
  body: { padding: 17, gap: 12 },
  note: { color: C.muted, fontSize: 13, lineHeight: 19 },
  error: { color: C.fail, fontSize: 13 },
  section: { color: C.muted, fontSize: 12, fontWeight: '700', textTransform: 'uppercase', paddingTop: 10 },
  card: { backgroundColor: C.panel, borderRadius: 14, borderWidth: StyleSheet.hairlineWidth, borderColor: C.line, padding: 13, gap: 10 },
  cardHead: { flexDirection: 'row', gap: 10 },
  cardText: { flex: 1, gap: 3 },
  cardTitle: { color: C.text, fontSize: 16, fontWeight: '700' },
  meta: { color: C.dim, fontSize: 12 },
  actions: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  primary: { minHeight: 40, borderRadius: 11, backgroundColor: C.accent, paddingHorizontal: 14, alignItems: 'center', justifyContent: 'center' },
  primaryText: { color: '#171a10', fontWeight: '700', fontSize: 14 },
  plain: { minHeight: 40, borderRadius: 11, backgroundColor: C.panel2, paddingHorizontal: 12, flexDirection: 'row', gap: 6, alignItems: 'center', justifyContent: 'center' },
  plainText: { color: C.text, fontSize: 14 },
  disabled: { opacity: 0.4 },
  form: { gap: 9, paddingTop: 4 },
  field: { minHeight: 44, borderRadius: 12, borderWidth: 1, borderColor: '#3a3d45', backgroundColor: C.panel2, color: C.text, paddingHorizontal: 12, paddingVertical: 10, fontSize: 14 },
  multi: { minHeight: 80, maxHeight: 160, textAlignVertical: 'top' },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 7 },
  chip: { borderRadius: 999, borderWidth: 1, borderColor: '#3a3d45', paddingHorizontal: 11, paddingVertical: 7 },
  chipOn: { backgroundColor: C.accent, borderColor: C.accent },
  chipText: { color: C.muted, fontSize: 13 },
  chipTextOn: { color: '#171a10', fontWeight: '700' },
  docRow: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingBottom: 8, borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: C.line },
  docName: { color: C.text, fontSize: 14 },
});
