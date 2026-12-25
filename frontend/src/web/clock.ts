/**
 * 전시용 시계: 페이지를 연 순간을 데이터를 받은 시각으로 맞춘다.
 * 그래야 "3분 전 업데이트"나 지금 시간대 표시가 언제 열어도 데이터와 어긋나지 않는다.
 */
import { takenAt } from "./demoData.ts";

const RealDate = Date;
const offset = RealDate.parse(takenAt) - RealDate.now();

globalThis.Date = class extends RealDate {
  constructor(...args: unknown[]) {
    if (args.length) super(...(args as [number]));
    else super(RealDate.now() + offset);
  }
  static now() {
    return RealDate.now() + offset;
  }
} as DateConstructor;

export { takenAt };
