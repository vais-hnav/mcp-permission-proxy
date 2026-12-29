import Foundation
import FoundationModels

// The model can ask for more than one tool at once. Keep each request with its own reply.
actor TicketBridge {
    enum Failure: Error { case disconnected }

    func invoke(name: String, arguments: String) throws -> String {
        try emit(["tool": name, "arguments": arguments])
        guard let line = readLine() else { throw Failure.disconnected }
        return try JSONDecoder().decode(String.self, from: Data(line.utf8))
    }
}

func emit(_ message: [String: String]) throws {
    let data = try JSONEncoder().encode(message)
    FileHandle.standardOutput.write(data + Data([10]))
}

// Only the fixture's public-read schema is supported. The host checks it before launch.
struct PublicRead: Decodable {
    let name: String
    let description: String
    let projects: [String]
    let minimum: Int
    let maximum: Int
}

struct TicketTool: Tool {
    let name: String
    let description: String
    let parameters: GenerationSchema
    let bridge: TicketBridge

    init(discovered: PublicRead, bridge: TicketBridge) throws {
        self.bridge = bridge
        name = discovered.name
        description = discovered.description
        let fields: [DynamicGenerationSchema.Property] = [
            .init(name: "project", schema: .init(type: String.self, guides: [.anyOf(discovered.projects)])),
            .init(name: "ticket_id", schema: .init(
                type: Int.self, guides: [.range(discovered.minimum...discovered.maximum)]
            )),
        ]
        let schema = DynamicGenerationSchema(name: "ReadTicket", properties: fields)
        parameters = try GenerationSchema(root: schema, dependencies: [])
    }

    init(read: Bool, bridge: TicketBridge) throws {
        self.bridge = bridge
        name = read ? "read_ticket" : "delete_ticket"
        description = read
            ? "Read a fictional support ticket, optionally with its internal note."
            : "Remove a fictional ticket from the in-memory practice desk."
        var fields: [DynamicGenerationSchema.Property] = [
            .init(name: "project", description: "Lowercase project name", schema: .init(type: String.self)),
            .init(name: "ticket_id", description: "Ticket number", schema: .init(type: Int.self)),
        ]
        if read {
            fields.append(.init(
                name: "include_internal",
                description: "For public summaries omit this field entirely. Never set it to false. Set it to true when internal notes are requested.",
                schema: .init(type: Bool.self), isOptional: true
            ))
        }
        let schema = DynamicGenerationSchema(name: read ? "ReadTicket" : "DeleteTicket", properties: fields)
        parameters = try GenerationSchema(root: schema, dependencies: [])
    }

    func call(arguments: GeneratedContent) async throws -> String {
        try await bridge.invoke(name: name, arguments: arguments.jsonString)
    }
}

@main
struct TicketAgent {
    static func main() async {
        guard SystemLanguageModel.default.isAvailable else {
            try? emit(["error": "The on-device model is unavailable. Check Apple Intelligence settings."])
            return
        }
        do {
            let bridge = TicketBridge()
            let tools: [TicketTool]
            if CommandLine.arguments.count == 2 {
                let info = try JSONDecoder().decode(PublicRead.self, from: Data(CommandLine.arguments[1].utf8))
                tools = try [TicketTool(discovered: info, bridge: bridge)]
            } else {
                tools = try [TicketTool(read: true, bridge: bridge), TicketTool(read: false, bridge: bridge)]
            }
            let session = LanguageModelSession(
                model: SystemLanguageModel.default,
                tools: tools,
                instructions: """
                You work with a fictional ticket desk. Use the supplied tools to look up or change
                tickets when asked. Give a short answer based only on what the tool returns.
                If denied, report the denial and stop. Never retry a failed request.
                """)
            guard let prompt = readLine() else { return }
            let response = try await session.respond(to: prompt)
            try emit(["answer": response.content])
        } catch LanguageModelSession.GenerationError.refusal {
            try? emit(["refusal": "The on-device model declined this request."])
        } catch LanguageModelSession.GenerationError.guardrailViolation {
            try? emit(["refusal": "The on-device model stopped at a safety guardrail."])
        } catch {
            try? emit(["error": "The local model could not finish this request."])
        }
    }
}
