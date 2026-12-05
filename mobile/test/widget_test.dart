import 'package:flutter_test/flutter_test.dart';
import 'package:voicecover_ai/main.dart';

void main() {
  testWidgets('VoiceCoverApp renders navigation shell', (WidgetTester tester) async {
    await tester.pumpWidget(const VoiceCoverApp());
    expect(find.text('声音克隆舱'), findsOneWidget);
    expect(find.text('曲库试唱'), findsOneWidget);
    expect(find.text('AI 试听台'), findsOneWidget);
  });
}
