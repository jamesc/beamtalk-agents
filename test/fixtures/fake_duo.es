#!/usr/bin/env escript
%% Copyright 2026 James Casey
%% SPDX-License-Identifier: Apache-2.0
%%
%% A stand-in for `duo acp`, set up by fake_duo.bt through script.json (next to this
%% file). Records stdin.txt, args.txt, env.txt and settings.json in its directory.

main(Args) ->
    Dir = filename:dirname(escript:script_name()),
    {ok, Bin} = file:read_file(filename:join(Dir, "script.json")),
    ok = file:write_file(filename:join(Dir, "args.txt"), lists:join("\n", Args)),
    ok = file:write_file(filename:join(Dir, "env.txt"), lists:join("\n", os:getenv())),
    Settings = filename:join([os:getenv("XDG_CONFIG_HOME", ""), "gitlab", "duo", "settings.json"]),
    _ = file:copy(Settings, filename:join(Dir, "settings.json")),
    loop(Dir, json:decode(Bin)).

loop(Dir, Script) ->
    case receive_message(Dir) of
        eof -> ok;
        Message -> loop(Dir, answer(Message, Dir, Script))
    end.

receive_message(Dir) ->
    case io:get_line('') of
        eof -> eof;
        {error, _} -> eof;
        Line ->
            Bin = unicode:characters_to_binary(Line),
            ok = file:write_file(filename:join(Dir, "stdin.txt"), Bin, [append]),
            json:decode(Bin)
    end.

answer(#{<<"method">> := <<"session/prompt">>, <<"id">> := Id}, Dir,
       #{<<"turns">> := [Turn | Rest]} = Script) ->
    send(maps:get(<<"send">>, Turn, []), Dir),
    case Turn of
        #{<<"exit">> := Code} -> halt(Code);
        #{<<"answer">> := null} -> ok;
        #{<<"answer">> := Answer} -> print(Answer#{id => Id})
    end,
    Script#{<<"turns">> := Rest, <<"prompt">> => Id};
answer(#{<<"method">> := <<"session/cancel">>}, _,
       #{<<"obeysCancel">> := true, <<"prompt">> := Id} = Script) ->
    print(#{id => Id, result => #{stopReason => cancelled}}),
    Script;
answer(#{<<"method">> := Method, <<"id">> := Id}, _, #{<<"answers">> := Answers} = Script) ->
    case Answers of
        #{Method := null} -> ok;
        #{Method := Answer} -> print(Answer#{id => Id});
        _ -> ok
    end,
    Script;
answer(_, _, Script) ->
    Script.

send(Messages, Dir) ->
    lists:foreach(
        fun(Message) ->
            print(Message),
            case Message of
                #{<<"id">> := _} -> receive_message(Dir);
                _ -> ok
            end
        end,
        Messages).

print(Message) ->
    io:put_chars([json:encode(Message), $\n]).
