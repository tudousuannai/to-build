using System;
using System.Collections.Generic;

namespace InteriorCad
{
    public struct WallBox
    {
        public double MinX, MinY, MaxX, MaxY;
        public WallBox(double minX, double minY, double maxX, double maxY)
        { MinX=minX; MinY=minY; MaxX=maxX; MaxY=maxY; }
    }

    public static class WallTolerance
    {
        static bool Overlaps(WallBox a, WallBox b) => a.MinX < b.MaxX && b.MinX < a.MaxX &&
                                                       a.MinY < b.MaxY && b.MinY < a.MaxY;

        // Compare boundaries only. The caller decides how to handle ambiguous matches.
        public static int[][] Candidates(WallBox[] before, WallBox[] after, double tolerance)
        {
            if (double.IsNaN(tolerance) || double.IsInfinity(tolerance) || tolerance < 0)
                throw new ArgumentOutOfRangeException(nameof(tolerance));
            var result = new int[before.Length][];
            for (int i=0; i<before.Length; i++)
            {
                var matches = new List<int>();
                var a = before[i];
                for (int j=0; j<after.Length; j++)
                {
                    var b = after[j];
                    if (Overlaps(a,b) && Math.Abs(a.MinX-b.MinX)<=tolerance &&
                        Math.Abs(a.MinY-b.MinY)<=tolerance && Math.Abs(a.MaxX-b.MaxX)<=tolerance &&
                        Math.Abs(a.MaxY-b.MaxY)<=tolerance) matches.Add(j);
                }
                result[i] = matches.ToArray();
            }
            return result;
        }

        // Only isolated, mutually unique pairs may be treated as retained.
        public static int[] IsolatedPairs(WallBox[] before, WallBox[] after, double tolerance)
        {
            var matches=Candidates(before,after,tolerance);
            var counts=new int[after.Length];
            foreach (var row in matches) foreach (var j in row) counts[j]++;
            var pairs=new int[before.Length];
            for (int i=0; i<before.Length; i++)
            {
                pairs[i]=-1;
                if (matches[i].Length!=1) continue;
                int j=matches[i][0];
                if (counts[j]!=1) continue;
                bool conflict=false;
                for (int k=0; k<before.Length; k++) if (k!=i &&
                    (Overlaps(before[k],before[i]) || Overlaps(before[k],after[j]))) conflict=true;
                for (int k=0; k<after.Length; k++) if (k!=j &&
                    (Overlaps(after[k],before[i]) || Overlaps(after[k],after[j]))) conflict=true;
                if (!conflict) pairs[i]=j;
            }
            return pairs;
        }
    }
}
