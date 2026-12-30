// macOS JavaScript for Automation. Batch property reads keep large libraries fast.
function run([id]) {
    const music = Application('Music'), ps = music.userPlaylists
    if (!id) {
        const names = ps.name(), smart = ps.smart(), kind = ps.specialKind(), cls = ps.class()
        return JSON.stringify(ps.persistentID().map((pid,i)=>({
            id:pid, name:names[i], ordinary:!smart[i] && kind[i]=='none' && cls[i]=='userPlaylist'
        })))
    }
    function songs(playlist) {
        const t = playlist.tracks
        if (!t.length) return []
        const ids=t.persistentID(), names=t.name(), artists=t.artist(), albums=t.album()
        if ([names,artists,albums].some(a=>a.length!==ids.length)) throw Error('列表已变化，请重试')
        return ids.map((pid,i)=>({id:pid,name:names[i],artist:artists[i],album:albums[i]}))
    }
    if (id === 'subscriptions') {
        const unique = new Map()
        for (const p of music.subscriptionPlaylists()) {
            const source = p.persistentID()
            for (const row of songs(p)) {
                if (!unique.has(row.id)) unique.set(row.id, {...row,subscription_id:source})
            }
        }
        return JSON.stringify(Array.from(unique.values()))
    }
    const playlist = id === 'library' ? music.libraryPlaylists[0] : ps.whose({persistentID:id})[0]
    return JSON.stringify(songs(playlist))
}
