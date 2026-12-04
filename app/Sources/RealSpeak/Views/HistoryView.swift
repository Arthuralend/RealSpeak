import SwiftUI

struct HistoryView: View {
    @Environment(AppModel.self) private var model
    @State private var selection: HistoryItem.ID?
    @State private var search = ""

    private var items: [HistoryItem] {
        guard !search.isEmpty else { return model.history }
        return model.history.filter {
            $0.text.localizedCaseInsensitiveContains(search) || $0.voiceName.localizedCaseInsensitiveContains(search)
        }
    }

    var body: some View {
        Table(items, selection: $selection) {
            TableColumn("Текст") { item in
                Text(item.text).lineLimit(2)
            }
            .width(min: 260, ideal: 420)
            TableColumn("Голос", value: \.voiceName).width(min: 80, ideal: 120)
            TableColumn("Язык") { item in Text(item.language.uppercased()) }.width(60)
            TableColumn("Длительность") { item in
                Text(String(format: "%d:%02d", Int(item.duration) / 60, Int(item.duration) % 60)).monospacedDigit()
            }
            .width(90)
            TableColumn("Движок", value: \.engine).width(min: 80, ideal: 130)
            TableColumn("Дата") { item in
                Text(item.date, format: .dateTime.day().month().hour().minute())
            }
            .width(110)
        }
        .contextMenu(forSelectionType: HistoryItem.ID.self) { ids in
            if let id = ids.first, let item = model.history.first(where: { $0.id == id }) {
                Button("Воспроизвести") { Task { await model.play(item) } }
                Button("Экспортировать…") { Task { await model.export(item) } }
                Button("Открыть в редакторе") { model.reuse(item) }
                Divider()
                Button("Удалить", role: .destructive) { Task { await model.deleteHistory(item) } }
            }
        } primaryAction: { ids in
            if let id = ids.first, let item = model.history.first(where: { $0.id == id }) {
                Task { await model.play(item) }
            }
        }
        .searchable(text: $search, prompt: "Поиск")
        .overlay {
            if model.history.isEmpty {
                ContentUnavailableView("Пока пусто", systemImage: "clock",
                                       description: Text("Здесь появятся все озвученные фрагменты."))
            }
        }
        .toolbar {
            ToolbarItemGroup {
                Button {
                    if let item = selected { Task { await model.export(item) } }
                } label: { Label("Экспорт", systemImage: "square.and.arrow.up") }
                .disabled(selected == nil)
                Button {
                    Task { await model.refreshAll() }
                } label: { Label("Обновить", systemImage: "arrow.clockwise") }
            }
        }
    }

    private var selected: HistoryItem? {
        selection.flatMap { id in model.history.first { $0.id == id } }
    }
}
